import csv
import shutil
import unittest
import uuid
from pathlib import Path

from inventario.database import connect, initialize_database
from inventario.domain import PaymentInput, RefundLineInput, SaleLineInput
from inventario.reporting import (CSVExportStrategy, PDFExportStrategy, ReportService,
                                  REPORT_FIELD_LABELS, report_display_value)
from inventario.sales_service import SalesService
from inventario.services import InventoryService


class ReportTests(unittest.TestCase):
    def setUp(self):
        self.root=Path(__file__).resolve().parent/f".reports-{uuid.uuid4().hex}"; self.root.mkdir()
        self.db=self.root/"report.sqlite3"; initialize_database(self.db)
        self.log=InventoryService(self.db); self.sales=SalesService(self.db); self.reports=ReportService(self.db)
        self.cd=self.log.create_location("CD","CD"); self.local=self.log.create_location("Local Norte","LOCAL")
        self.local2=self.log.create_location("Local Sur","LOCAL")
        cat=self.log.create_category("Cat")
        self.product=self.log.create_product("REP-1","Producto A",cat,1000,400,2)
        self.other=self.log.create_product("REP-2","Producto B",cat,500,200,1)
        # El producto A entra al disponible por logística; B queda pendiente.
        order=self.log.create_replenishment(self.local,[(self.product,5),(self.other,2)])
        with connect(self.db) as c: lines={r["product_id"]:r["id"] for r in c.execute("SELECT id,product_id FROM replenishment_lines WHERE replenishment_id=?",(order,))}
        note=self.log.create_delivery_note(order,"REP-REM-1")
        pa=self.log.create_package(note,"REP-BULTO-1"); self.log.add_package_line(pa,lines[self.product],5); self.log.seal_package(pa,"REP-SELLO-1"); self.log.dispatch_package(pa); self.log.receive_package(pa,True); self.log.verify_package(pa); self.log.verify_delivery_note(note)
        note_pending=self.log.create_delivery_note(order,"REP-REM-PEND")
        pb=self.log.create_package(note_pending,"REP-BULTO-2"); self.log.add_package_line(pb,lines[self.other],2); self.log.seal_package(pb,"REP-SELLO-2"); self.log.dispatch_package(pb); self.log.receive_package(pb,True)
        sale=self.sales.register_sale(self.local,[SaleLineInput(self.product,2)],[PaymentInput("EFECTIVO",2000)])
        with connect(self.db) as c:
            self.sale_id=sale; self.sale_line=c.execute("SELECT id FROM sale_lines WHERE sale_id=?",(sale,)).fetchone()[0]
            c.execute("UPDATE sales SET occurred_at='2026-05-10 12:00:00' WHERE id=?",(sale,))
            c.execute("UPDATE cash_movements SET occurred_at='2026-05-10 12:00:00' WHERE sale_id=?",(sale,))
        self.sales.refund_sale(sale,[RefundLineInput(self.sale_line,1,"DANADO")],"EFECTIVO")
        with connect(self.db) as c:
            c.execute("UPDATE cash_movements SET occurred_at='2026-05-11 12:00:00' WHERE movement_type='REINTEGRO'")
            c.execute("UPDATE refunds SET occurred_at='2026-05-11 12:00:00'")
        # Bulto rechazado con cantidad retenida; registrar merma explícita menor a lo rechazado.
        order2=self.log.create_replenishment(self.local,[(self.product,3)])
        with connect(self.db) as c: line2=c.execute("SELECT id FROM replenishment_lines WHERE replenishment_id=?",(order2,)).fetchone()[0]
        note2=self.log.create_delivery_note(order2,"REP-REM-2"); rejected=self.log.create_package(note2,"REP-BULTO-X")
        self.log.add_package_line(rejected,line2,3); self.log.seal_package(rejected,"REP-SELLO-X"); self.log.dispatch_package(rejected); self.log.receive_package(rejected,False)
        with connect(self.db) as c:
            c.execute("UPDATE packages SET received_at='2026-05-12 12:00:00' WHERE id=?",(rejected,))
            c.execute("INSERT INTO inventory_movements(product_id,location_id,quantity,condition,operation_type,operation_id,note) VALUES (?,?,1,'MERMA','RECHAZO_LOGISTICO',?,'merma comprobada')",(self.product,self.local,rejected))

    def tearDown(self): shutil.rmtree(self.root,ignore_errors=True)

    def test_revenue_date_location_method_and_net(self):
        all_methods=self.reports.revenue("2026-05-10","2026-05-11",self.local,None)
        self.assertEqual(len(all_methods),2)
        rows=self.reports.revenue("2026-05-10","2026-05-11",self.local,"EFECTIVO")
        self.assertEqual(len(rows),2)
        self.assertEqual((rows[0]["collections_cents"],rows[0]["refunds_cents"],rows[0]["net_cents"]),(2000,0,2000))
        self.assertEqual((rows[1]["collections_cents"],rows[1]["refunds_cents"],rows[1]["net_cents"]),(0,1000,-1000))
        self.assertEqual(self.reports.revenue("2026-05-10","2026-05-10",self.local,"DEBITO"),[])

    def test_utc_night_is_previous_business_day_in_argentina(self):
        with connect(self.db) as c:
            c.execute("UPDATE sales SET occurred_at='2026-05-10 01:00:00' WHERE id=?",(self.sale_id,))
            c.execute("UPDATE cash_movements SET occurred_at='2026-05-10 01:00:00' WHERE sale_id=?",(self.sale_id,))
        revenue=self.reports.revenue("2026-05-09","2026-05-09",self.local)
        margin=self.reports.product_margin("2026-05-09","2026-05-09",self.local)
        self.assertEqual((len(revenue),revenue[0]["date"],revenue[0]["collections_cents"]),(1,"2026-05-09",2000))
        self.assertEqual((len(margin),margin[0]["sold_quantity"]),(1,2))

    def test_margin_uses_historical_cost_and_deducts_refund(self):
        with connect(self.db) as c: c.execute("UPDATE products SET price_cents=9900,reference_cost_cents=8800 WHERE id=?",(self.product,))
        row=self.reports.product_margin("2026-05-10","2026-05-10",self.local)[0]
        self.assertEqual((row["sold_quantity"],row["returned_quantity"],row["net_quantity"]),(2,0,2))
        self.assertEqual(row["estimated_margin_cents"],1200)
        refund_row=self.reports.product_margin("2026-05-11","2026-05-11",self.local)[0]
        self.assertEqual((refund_row["returned_quantity"],refund_row["estimated_margin_cents"]),(1,-1000))

    def test_stock_report_excludes_pending_from_available_and_flags_minimum(self):
        rows=self.reports.stock_levels(self.local)
        a=next(r for r in rows if r["product_id"]==self.product); b=next(r for r in rows if r["product_id"]==self.other)
        self.assertEqual((a["available_quantity"],a["pending_quantity"],a["minimum_stock"],a["at_minimum"]),(3,0,2,0))
        self.assertEqual((b["available_quantity"],b["pending_quantity"],b["at_minimum"]),(0,2,1))

    def test_rejected_report_separates_reported_loss_from_rejected_quantity(self):
        rows=self.reports.rejected_packages("2026-05-12","2026-05-12",self.local)
        self.assertEqual(len(rows),1)
        self.assertEqual((rows[0]["delivery_note"],rows[0]["package"],rows[0]["rejected_quantity"],rows[0]["recorded_merma_quantity"]),("REP-REM-2","REP-BULTO-X",3,1))

    def test_csv_and_pdf_strategies_export(self):
        rows=self.reports.revenue("2026-05-10","2026-05-11")
        csv_path=self.root/"out.csv"; pdf_path=self.root/"out.pdf"
        self.reports.export("revenue",rows,csv_path,CSVExportStrategy())
        with csv_path.open(encoding="utf-8-sig",newline="") as f:
            exported=list(csv.DictReader(f))
        self.assertEqual(len(exported),2)
        self.assertIn("Fecha",exported[0])
        self.assertIn("Cobros (centavos)",exported[0])
        self.assertEqual(exported[0]["Medio de pago"],"Efectivo")
        self.assertEqual(exported[0]["Fecha"],"10-05-2026")
        try: self.reports.export("revenue",rows,pdf_path,PDFExportStrategy())
        except RuntimeError as exc:
            self.skipTest(str(exc))
        self.assertTrue(pdf_path.exists()); self.assertGreater(pdf_path.stat().st_size,500)

    def test_all_report_fields_have_spanish_labels(self):
        reports=(self.reports.revenue(),self.reports.product_margin(),
                 self.reports.stock_levels(),self.reports.rejected_packages())
        for rows in reports:
            self.assertTrue(rows)
            self.assertFalse(set(rows[0])-REPORT_FIELD_LABELS.keys())
        self.assertEqual(report_display_value("at_minimum",1),"Sí")
        self.assertEqual(report_display_value("at_minimum",0),"No")


if __name__=="__main__": unittest.main()
