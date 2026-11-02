import shutil
import unittest
import uuid
from pathlib import Path

from inventario.database import initialize_database, connect
from inventario.domain import PaymentInput, RefundLineInput, SaleLineInput
from inventario.sales_service import SalesService


class SalesServiceTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(__file__).resolve().parent / f".test-db-{uuid.uuid4().hex}"
        self.root.mkdir()
        self.db_path = self.root / "test.sqlite3"
        initialize_database(self.db_path)
        with connect(self.db_path) as db:
            self.cd = db.execute("INSERT INTO locations(name,location_type) VALUES ('CD','CD')").lastrowid
            self.local = db.execute("INSERT INTO locations(name,location_type) VALUES ('Local','LOCAL')").lastrowid
            self.category = db.execute("INSERT INTO categories(name) VALUES ('Cat')").lastrowid
            self.product = db.execute("""INSERT INTO products(code,name,category_id,price_cents,reference_cost_cents,minimum_stock)
                VALUES ('SKU','Producto',?,1250,700,1)""", (self.category,)).lastrowid
            db.execute("INSERT INTO inventory_balances(product_id,location_id,available_quantity,pending_quantity) VALUES (?,?,5,0)", (self.product,self.local))
        self.service = SalesService(self.db_path)

    def tearDown(self):
        shutil.rmtree(self.root, ignore_errors=True)

    def stock(self):
        with connect(self.db_path) as db:
            return db.execute("SELECT available_quantity,pending_quantity FROM inventory_balances WHERE product_id=? AND location_id=?",(self.product,self.local)).fetchone()

    def counts(self):
        with connect(self.db_path) as db:
            return {t: db.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in ("sales","sale_lines","payments","receipts","cash_movements")}

    def test_sale_receipt_split_payments_and_historical_prices(self):
        sid=self.service.register_sale(self.local,[SaleLineInput(self.product,2)],
            [PaymentInput("EFECTIVO",1000),PaymentInput("DEBITO",1500)])
        with connect(self.db_path) as db:
            sale=db.execute("SELECT total_cents FROM sales WHERE id=?",(sid,)).fetchone()
            line=db.execute("SELECT unit_price_cents,unit_cost_cents FROM sale_lines WHERE sale_id=?",(sid,)).fetchone()
            receipt=db.execute("SELECT number FROM receipts WHERE sale_id=?",(sid,)).fetchone()
            self.assertEqual(db.execute("SELECT COUNT(*) FROM cash_movements WHERE sale_id=?",(sid,)).fetchone()[0],2)
        self.assertEqual(sale[0],2500); self.assertEqual(tuple(line),(1250,700)); self.assertTrue(receipt[0].startswith("T-"))
        self.assertEqual(tuple(self.stock()),(3,0))

    def test_invalid_sale_lines_and_payment_total_do_not_mutate(self):
        for lines,payments in [([], [PaymentInput("EFECTIVO",1250)]),
            ([SaleLineInput(self.product,1)],[]),
            ([SaleLineInput(self.product,1)],[PaymentInput("EFECTIVO",1000)]),
            ([SaleLineInput(self.product,0)],[PaymentInput("EFECTIVO",0)])]:
            with self.assertRaises(ValueError): self.service.register_sale(self.local,lines,payments)
        self.assertEqual(self.counts(),dict.fromkeys(self.counts(),0)); self.assertEqual(tuple(self.stock()),(5,0))

    def test_insufficient_stock_fails(self):
        with self.assertRaisesRegex(ValueError,"Stock insuficiente"):
            self.service.register_sale(self.local,[SaleLineInput(self.product,6)],[PaymentInput("EFECTIVO",7500)])
        self.assertEqual(tuple(self.stock()),(5,0)); self.assertEqual(self.counts()["sales"],0)

    def test_cash_change_is_not_kept_in_cash_or_payments(self):
        sid=self.service.register_sale(self.local,[SaleLineInput(self.product,1)],[PaymentInput('EFECTIVO',2000)])
        with connect(self.db_path) as db:
            self.assertEqual(db.execute('SELECT SUM(amount_cents) FROM payments WHERE sale_id=?',(sid,)).fetchone()[0],1250)
            self.assertEqual(db.execute('SELECT SUM(amount_cents) FROM cash_movements WHERE sale_id=?',(sid,)).fetchone()[0],1250)
        self.assertEqual(tuple(self.stock()),(4,0))

    def test_insufficient_cash_and_excess_electronic_do_not_mutate(self):
        with self.assertRaisesRegex(ValueError,'Importe Insuficiente'):
            self.service.register_sale(self.local,[SaleLineInput(self.product,1)],[PaymentInput('EFECTIVO',1000)])
        with self.assertRaises(ValueError):
            self.service.register_sale(self.local,[SaleLineInput(self.product,1)],[PaymentInput('DEBITO',2000)])
        self.assertEqual(self.counts()['sales'],0)
        self.assertEqual(tuple(self.stock()),(5,0))

    def test_valid_refund_restock_and_damaged_to_merma(self):
        sid=self.service.register_sale(self.local,[SaleLineInput(self.product,3)],[PaymentInput("CREDITO",3750)])
        with connect(self.db_path) as db: line=db.execute("SELECT id FROM sale_lines WHERE sale_id=?",(sid,)).fetchone()[0]
        rid=self.service.refund_sale(sid,[RefundLineInput(line,1,"VENDIBLE"),RefundLineInput(line,1,"DANADO")],"CREDITO")
        self.assertGreater(rid,0); self.assertEqual(tuple(self.stock()),(3,0))
        with connect(self.db_path) as db:
            self.assertEqual(db.execute("SELECT SUM(total_cents) FROM refunds WHERE sale_id=?",(sid,)).fetchone()[0],2500)
            self.assertEqual(db.execute("SELECT quantity FROM inventory_movements WHERE operation_type='DEVOLUCION' AND condition='MERMA'").fetchone()[0],1)
            self.assertEqual(tuple(db.execute("SELECT movement_type,amount_cents FROM cash_movements WHERE refund_id=?",(rid,)).fetchone()),("REINTEGRO",2500))

    def test_duplicate_or_excessive_refund_rejected(self):
        sid=self.service.register_sale(self.local,[SaleLineInput(self.product,1)],[PaymentInput("EFECTIVO",1250)])
        with connect(self.db_path) as db: line=db.execute("SELECT id FROM sale_lines WHERE sale_id=?",(sid,)).fetchone()[0]
        self.service.refund_sale(sid,[RefundLineInput(line,1,"DANADO")],"EFECTIVO")
        before=self.counts()
        with self.assertRaises(ValueError): self.service.refund_sale(sid,[RefundLineInput(line,1,"VENDIBLE")],"EFECTIVO")
        with self.assertRaises(ValueError): self.service.refund_sale(sid,[RefundLineInput(999,1,"VENDIBLE")],"EFECTIVO")
        self.assertEqual(self.counts(),before)

    def test_refund_history_reads_sqlite_details_and_filters(self):
        first_sale=self.service.register_sale(self.local,[SaleLineInput(self.product,3)],
            [PaymentInput("EFECTIVO",3750)],receipt_number="HIST-UNO")
        second_sale=self.service.register_sale(self.local,[SaleLineInput(self.product,1)],
            [PaymentInput("DEBITO",1250)],receipt_number="HIST-DOS")
        first_line=self.service.sale_lines(first_sale)[0]["id"]
        second_line=self.service.sale_lines(second_sale)[0]["id"]
        first_refund=self.service.refund_sale(first_sale,[RefundLineInput(first_line,1,"VENDIBLE"),
            RefundLineInput(first_line,1,"DANADO")],"TRANSFERENCIA","Cambio de producto")
        second_refund=self.service.refund_sale(second_sale,[RefundLineInput(second_line,1,"DANADO")],
            "EFECTIVO","Producto roto")
        with connect(self.db_path) as db:
            db.execute("UPDATE refunds SET occurred_at=? WHERE id=?",("2026-05-10 12:00:00",first_refund))
            db.execute("UPDATE refunds SET occurred_at=? WHERE id=?",("2026-05-11 12:00:00",second_refund))
        fresh_service=SalesService(self.db_path)
        history=fresh_service.refund_history()
        self.assertEqual([row["id"] for row in history],[second_refund,first_refund])
        self.assertEqual((history[1]["receipt_number"],history[1]["location"],
                          history[1]["total_cents"],history[1]["refund_method"],history[1]["reason"]),
                         ("HIST-UNO","Local",2500,"TRANSFERENCIA","Cambio de producto"))
        details=fresh_service.refund_details(first_refund)
        self.assertEqual([(row["product_name"],row["quantity"],row["condition"])
                          for row in details],[("Producto",1,"VENDIBLE"),("Producto",1,"DANADO")])
        self.assertEqual([row["id"] for row in fresh_service.refund_history("2026-05-10","2026-05-10")],
                         [first_refund])
        self.assertEqual([row["id"] for row in fresh_service.refund_history(sale_query="hist-dos")],
                         [second_refund])
        self.assertEqual([row["id"] for row in fresh_service.refund_history(sale_query=str(first_sale))],
                         [first_refund])
        self.assertEqual(fresh_service.refund_history("2026-05-12","2026-05-13"),[])
        with self.assertRaises(ValueError): fresh_service.refund_history("2026-05-12","2026-05-10")

    def test_sale_rolls_back_if_receipt_creation_fails(self):
        def fail(_db, _sale_id): raise RuntimeError("fallo simulado al emitir comprobante")
        with self.assertRaisesRegex(RuntimeError,"simulado"):
            self.service.register_sale(self.local,[SaleLineInput(self.product,2)],[PaymentInput("EFECTIVO",2500)],receipt_failure_hook=fail)
        self.assertEqual(tuple(self.stock()),(5,0))
        self.assertEqual(self.counts(),dict.fromkeys(self.counts(),0))


if __name__ == "__main__":
    unittest.main()


