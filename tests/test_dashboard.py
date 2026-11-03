"""Regresiones del tablero sobre SQLite aislada, con stock generado por logística."""

import gc
import tempfile
import unittest
from contextlib import closing
from datetime import date
from pathlib import Path

from inventario.database import connect, initialize_database
from inventario.dashboard_service import DashboardService
from inventario.domain import PaymentInput, SaleLineInput, RefundLineInput
from inventario.services import InventoryService
from inventario.sales_service import SalesService
from inventario.reporting import ReportService, CSVExportStrategy, PDFExportStrategy, REPORT_FIELD_LABELS


class DashboardTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name)/"dashboard.sqlite3"
        initialize_database(self.path)
        self.inv = InventoryService(self.path)
        self.sales = SalesService(self.path)
        self.service = DashboardService(self.path)
        self.reports = ReportService(self.path)
        self.inv.create_location("CD","CD")
        self.north = self.inv.create_location("Norte","LOCAL")
        self.south = self.inv.create_location("Sur","LOCAL")
        cat = self.inv.create_category("Alimentos")
        self.a = self.inv.create_product("A","Arroz",cat,10000,4000,10)
        self.b = self.inv.create_product("B","Aceite",cat,20000,10000,4)
        self.serial = 0

    def tearDown(self):
        gc.collect()
        self.tmp.cleanup()

    def package(self, order, product, quantity, state="Verificado"):
        self.serial += 1
        note = self.inv.create_delivery_note(order,f"R{self.serial}")
        package = self.inv.create_package(note,f"B{self.serial}")
        line = next(r for r in self.inv.replenishment_lines(order) if r["product_id"]==product)
        self.inv.add_package_line(package,line["id"],quantity)
        if state=="Preparado": return package
        self.inv.seal_package(package,f"S{self.serial}")
        if state=="Precintado": return package
        self.inv.dispatch_package(package)
        if state=="En tránsito": return package
        self.inv.receive_package(package,state!="Rechazado")
        if state=="Verificado": self.inv.verify_package(package)
        return package

    def supply(self, location, product, quantity):
        order = self.inv.create_replenishment(location,[(product,quantity)])
        return self.package(order,product,quantity)

    def sale(self, location, lines, stamp):
        prices = {self.a:10000,self.b:20000}
        total = sum(prices[p]*q for p,q in lines)
        sid = self.sales.register_sale(location,[SaleLineInput(p,q) for p,q in lines],
            [PaymentInput("EFECTIVO",total//2),PaymentInput("DEBITO",total-total//2)])
        with closing(connect(self.path)) as db, db:
            db.execute("UPDATE sales SET occurred_at=? WHERE id=?",(stamp,sid))
            db.execute("UPDATE cash_movements SET occurred_at=? WHERE sale_id=?",(stamp,sid))
        return sid

    def refund(self, sid, product, quantity, condition, stamp):
        line = next(r for r in self.sales.sale_lines(sid) if r["product_id"]==product)
        rid = self.sales.refund_sale(sid,[RefundLineInput(line["id"],quantity,condition)],"EFECTIVO")
        with closing(connect(self.path)) as db, db:
            db.execute("UPDATE refunds SET occurred_at=? WHERE id=?",(stamp,rid))
            db.execute("UPDATE cash_movements SET occurred_at=? WHERE refund_id=?",(stamp,rid))
        return rid

    def test_net_margin_old_sale_returns_and_split_payments_are_consistent(self):
        self.supply(self.north,self.a,10)
        self.supply(self.north,self.b,4)
        old = self.sale(self.north,[(self.a,3)],"2026-04-30 12:00:00")
        self.sale(self.north,[(self.a,2),(self.b,1)],"2026-05-10 12:00:00")
        self.refund(old,self.a,1,"VENDIBLE","2026-05-11 12:00:00")
        self.refund(old,self.a,1,"DANADO","2026-05-12 12:00:00")
        with closing(connect(self.path)) as db,db:
            db.execute("UPDATE products SET price_cents=999999,reference_cost_cents=999999 WHERE id=?",(self.a,))
        d = self.service.snapshot("2026-05-01","2026-05-31",self.north)
        t = d["totals"]
        self.assertEqual((t["gross_sales_cents"],t["refunds_cents"],t["net_cents"],t["cost_cents"],t["estimated_margin_cents"]),
                         (40000,20000,20000,14000,6000))
        self.assertEqual(t["margin_percent"],30)
        self.assertEqual(sum(r["net_cents"] for r in d["timeline"]),20000)
        self.assertEqual(sum(r["net_cents"] for r in d["branches"]),20000)
        self.assertEqual(sum(r["net_cents"] for r in d["ranking"]),20000)
        self.assertEqual(sum(r["net_cents"] for r in d["cash"]),20000)
        self.assertEqual(sum(r["estimated_margin_cents"] for r in self.reports.product_margin("2026-05-01","2026-05-31",self.north)),6000)

    def test_refund_only_period_preserves_negative_values(self):
        self.supply(self.north,self.a,2)
        sid = self.sale(self.north,[(self.a,2)],"2026-04-10 12:00:00")
        self.refund(sid,self.a,1,"DANADO","2026-05-10 12:00:00")
        d = self.service.snapshot("2026-05-01","2026-05-31")
        self.assertEqual(d["totals"]["net_cents"],-10000)
        self.assertEqual(d["totals"]["estimated_margin_cents"],-10000)
        self.assertIsNone(d["totals"]["margin_percent"])
        self.assertIsNone(d["branches"][0]["participation_percent"])

    def test_dates_local_day_location_previous_period_and_grouping(self):
        self.supply(self.north,self.a,5)
        self.supply(self.south,self.a,5)
        self.sale(self.north,[(self.a,1)],"2026-05-02 02:59:59") # 1 de mayo AR
        self.sale(self.north,[(self.a,2)],"2026-05-02 03:00:00")
        self.sale(self.south,[(self.a,3)],"2026-05-02 12:00:00")
        d = self.service.snapshot("2026-05-02","2026-05-02",self.north)
        self.assertEqual(d["totals"]["net_cents"],20000)
        self.assertEqual(d["previous"]["net_cents"],10000)
        self.assertEqual(d["totals"]["variation_percent"],100)
        all_stores = self.service.snapshot("2026-05-02","2026-05-02")
        self.assertEqual(all_stores["totals"]["net_cents"],50000)
        self.assertEqual(all_stores["branches"][0]["location_id"],self.south)
        for group in ("day","week","month"):
            data = self.service.snapshot("2026-05-01","2026-06-01",grouping=group)
            self.assertEqual(sum(r["net_cents"] for r in data["timeline"]),60000)

    def test_partial_rejected_pending_and_replacement_do_not_double_count(self):
        order = self.inv.create_replenishment(self.north,[(self.a,8)])
        self.package(order,self.a,3)
        rejected = self.package(order,self.a,2,"Rechazado")
        waiting = self.package(order,self.a,1,"Recibido")
        self.package(order,self.a,1,"En tránsito")
        self.package(order,self.a,1,"Preparado")
        row = next(r for r in self.service.inventory(self.north) if r["product_id"]==self.a)
        self.assertEqual((row["available_quantity"],row["outstanding_quantity"],row["suggested_quantity"]),(3,5,2))
        self.assertEqual((row["unpacked_quantity"],row["preparing_quantity"],row["transit_quantity"],row["verification_quantity"]),(2,1,1,1))
        self.inv.verify_package(waiting)
        self.package(order,self.a,2)
        row = next(r for r in self.service.inventory(self.north) if r["product_id"]==self.a)
        self.assertEqual((row["available_quantity"],row["outstanding_quantity"],row["suggested_quantity"]),(6,2,2))
        self.assertEqual(row["unpacked_quantity"],0)
        self.assertEqual(row["cd_availability"],"No administrado")
        self.assertEqual(next(p["status"] for p in self.inv.packages() if p["id"]==rejected),"Rechazado")

    def test_draft_order_covers_need_and_closed_or_cancelled_orders_do_not(self):
        order = self.inv.create_replenishment(self.north,[(self.a,10)])
        row = next(r for r in self.service.inventory(self.north) if r["product_id"]==self.a)
        self.assertEqual((row["outstanding_quantity"],row["suggested_quantity"],row["coverage"]),(10,0,"Cubierto por reposición pendiente"))
        with closing(connect(self.path)) as db,db:
            db.execute("UPDATE replenishments SET status='CANCELADA' WHERE id=?",(order,))
        row = next(r for r in self.service.inventory(self.north) if r["product_id"]==self.a)
        self.assertEqual(row["suggested_quantity"],10)
        self.supply(self.north,self.a,10)
        row = next(r for r in self.service.inventory(self.north) if r["product_id"]==self.a)
        self.assertEqual((row["available_quantity"],row["outstanding_quantity"],row["stock_status"]),(10,0,"Normal"))

    def test_inventory_is_current_even_in_empty_historical_period(self):
        self.supply(self.north,self.a,10)
        a = self.service.snapshot("2001-01-01","2001-01-01",self.north)
        b = self.service.snapshot("2026-05-01","2026-05-31",self.north)
        self.assertEqual(a["inventory"],b["inventory"])
        self.assertEqual((a["below_minimum"],a["zero_stock"]),(1,1))
        self.assertEqual(a["totals"]["net_cents"],0)
        self.assertIsNone(a["totals"]["variation_percent"])
        self.assertIsNone(a["transit_hours"])

    def test_suggestion_confirmation_detects_changed_balance_and_rolls_back(self):
        rows = self.service.inventory(self.north)
        token = self.service.stock_token(rows)
        self.supply(self.north,self.a,1)
        before = len(self.inv.replenishments())
        with self.assertRaisesRegex(ValueError,"Cambió"):
            self.inv.create_replenishment(self.north,[(self.a,10)],expected_stock=token)
        self.assertEqual(len(self.inv.replenishments()),before)
        token = self.service.stock_token(self.service.inventory(self.north))
        self.inv.create_replenishment(self.north,[(self.a,9)],expected_stock=token)
        self.assertEqual(len(self.inv.replenishments()),before+1)
        with self.assertRaises(ValueError):
            self.inv.create_replenishment(self.north,[(self.a,9)],expected_stock=token)

    def test_logistics_averages_per_package_not_per_product_and_filters(self):
        pa = self.supply(self.north,self.a,2)
        pb = self.supply(self.north,self.b,2)
        pc = self.supply(self.south,self.a,1)
        with closing(connect(self.path)) as db,db:
            for pid,hours in [(pa,4),(pb,8),(pc,24)]:
                db.execute("UPDATE packages SET dispatched_at='2026-05-01 12:00:00',received_at=datetime('2026-05-01 12:00:00',?) WHERE id=?",(f"+{hours} hours",pid))
        d = self.service.snapshot("2026-05-01","2026-05-02")
        self.assertAlmostEqual(d["transit_hours"],12,places=5)
        self.assertEqual(d["timed_count"],3)
        rows = self.reports.logistics_performance("2026-05-01","2026-05-02",self.north)
        self.assertEqual(len(rows),1)
        self.assertAlmostEqual(rows[0]["transit_hours"],6,places=5)
        self.assertEqual(rows[0]["dispatched_count"],2)
        self.assertEqual(self.reports.logistics_performance("2026-05-03","2026-05-03"),[])

    def test_rejection_and_unverified_stock_are_not_available_and_activity_is_unique(self):
        order = self.inv.create_replenishment(self.north,[(self.a,10)])
        self.package(order,self.a,3,"Rechazado")
        self.package(order,self.a,7,"Recibido")
        start,end = self.service.period("today")
        d = self.service.snapshot(start.isoformat(),end.isoformat(),self.north)
        self.assertEqual(d["states"],{"Rechazado":1,"Recibido":1})
        row = next(r for r in d["inventory"] if r["product_id"]==self.a)
        self.assertEqual((row["available_quantity"],row["pending_quantity"],row["outstanding_quantity"]),(0,7,10))
        self.assertEqual(len(d["rejections"]),1)
        self.assertEqual(d["logistics"][0]["rejected_count"],1)
        self.assertEqual(len(d["activity"]),len({r["event_key"] for r in d["activity"]}))
        self.assertEqual(sum(r["kind"]=="Recibido" for r in d["activity"]),1)

    def test_presets_validation_and_empty_database(self):
        self.assertEqual(self.service.period("previous_month",date(2026,3,10)),(date(2026,2,1),date(2026,2,28)))
        self.assertEqual(self.service.period("week",date(2026,1,3)),(date(2025,12,28),date(2026,1,3)))
        for start,end in [("2026-02-30","2026-03-01"),("2026-06-01","2026-01-01"),(None,None)]:
            with self.assertRaises(ValueError): self.service.period("custom",start=start,end=end)
        empty = Path(self.tmp.name)/"empty.sqlite3"
        initialize_database(empty)
        data = DashboardService(empty).snapshot("2026-05-01","2026-05-31")
        self.assertEqual(data["inventory"],[])
        self.assertEqual(data["totals"]["net_cents"],0)
        self.assertEqual(len(data["timeline"]),31)

    def test_new_reports_export_with_spanish_fields(self):
        self.supply(self.north,self.a,1)
        for name,rows in [("inventory_needs",self.reports.inventory_needs(self.north)),
                          ("logistics_performance",self.reports.logistics_performance(location_id=self.north))]:
            self.assertTrue(rows)
            self.assertFalse(set(rows[0])-REPORT_FIELD_LABELS.keys())
            for extension,strategy in [("csv",CSVExportStrategy()),("pdf",PDFExportStrategy())]:
                output = Path(self.tmp.name)/f"{name}.{extension}"
                self.reports.export(name,rows,output,strategy)
                self.assertGreater(output.stat().st_size,100)


if __name__=="__main__":
    unittest.main()
