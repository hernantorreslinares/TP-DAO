"""Integración logística→ventas: cada prueba usa una SQLite aislada."""

import shutil
import unittest
import uuid
from pathlib import Path

from inventario.database import connect, initialize_database
from inventario.domain import PaymentInput, SaleLineInput
from inventario.sales_service import SalesService
from inventario.services import InventoryService


class LogisticsSalesIntegrationTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(__file__).resolve().parent / f".integration-{uuid.uuid4().hex}"
        self.root.mkdir()
        self.db = self.root / "integration.sqlite3"
        initialize_database(self.db)
        self.logistics = InventoryService(self.db)
        self.sales = SalesService(self.db)
        self.cd = self.logistics.create_location("CD", "CD")
        self.local = self.logistics.create_location("Local", "LOCAL")
        category = self.logistics.create_category("Catálogo")
        self.product = self.logistics.create_product("SKU-INT", "Producto", category, 250, 100, 1)

    def tearDown(self):
        shutil.rmtree(self.root, ignore_errors=True)

    def shipment(self, quantities, note_number):
        order = self.logistics.create_replenishment(self.local, [(self.product, sum(quantities))])
        with connect(self.db) as conn:
            line_id = conn.execute("SELECT id FROM replenishment_lines WHERE replenishment_id=?", (order,)).fetchone()[0]
        note = self.logistics.create_delivery_note(order, note_number)
        packages = []
        for index, quantity in enumerate(quantities, 1):
            package = self.logistics.create_package(note, f"{note_number}-B{index}")
            self.logistics.add_package_line(package, line_id, quantity)
            self.logistics.seal_package(package, f"S-{note_number}-{index}")
            packages.append(package)
        for package in packages:
            self.logistics.dispatch_package(package)
        return note, packages

    def balance(self):
        row = self.logistics.stock(self.product, self.local)
        return (row[0]["available_quantity"], row[0]["pending_quantity"]) if row else (0, 0)

    def effects(self):
        with connect(self.db) as conn:
            return (conn.execute("SELECT COUNT(*) FROM sales").fetchone()[0],
                    conn.execute("SELECT COUNT(*) FROM cash_movements").fetchone()[0],
                    conn.execute("SELECT COALESCE(SUM(available_quantity),0),COALESCE(SUM(pending_quantity),0) FROM inventory_balances WHERE product_id=? AND location_id=?", (self.product,self.local)).fetchone())

    def try_sale(self, quantity):
        return self.sales.register_sale(self.local, [SaleLineInput(self.product, quantity)],
                                        [PaymentInput("EFECTIVO", quantity * 250)])

    def test_verified_package_stock_can_be_sold(self):
        note, (package,) = self.shipment([3], "R-VER")
        self.logistics.receive_package(package, True)
        self.assertEqual(self.balance(), (0, 3))
        self.logistics.verify_package(package)
        self.assertEqual(self.balance(), (3, 0))
        self.logistics.verify_delivery_note(note)
        self.assertEqual(self.balance(), (3, 0))
        sale = self.try_sale(2)
        self.assertGreater(sale, 0)
        self.assertEqual(self.balance(), (1, 0))

    def test_same_product_can_be_added_again_until_requested_total(self):
        order = self.logistics.create_replenishment(self.local, [(self.product, 4)])
        line_id = self.logistics.replenishment_lines(order)[0]["id"]
        note = self.logistics.create_delivery_note(order, "R-REPEAT")
        first = self.logistics.create_package(note, "B-REPEAT-1")
        second = self.logistics.create_package(note, "B-REPEAT-2")
        self.logistics.add_package_line(first, line_id, 1)
        self.logistics.add_package_line(first, line_id, 1)
        self.logistics.add_package_line(second, line_id, 1)
        self.assertEqual(self.logistics.package_lines(first)[0]["quantity"], 2)
        self.assertEqual(self.logistics.replenishment_lines(order)[0]["allocated_quantity"], 3)
        with self.assertRaisesRegex(Exception, "supera la cantidad solicitada"):
            self.logistics.add_package_line(first, line_id, 2)
        self.assertEqual(self.logistics.package_lines(first)[0]["quantity"], 2)
        self.assertEqual(self.logistics.replenishment_lines(order)[0]["allocated_quantity"], 3)
        self.logistics.add_package_line(first, line_id, 1)
        self.assertEqual(self.logistics.package_lines(first)[0]["quantity"], 3)
        self.assertEqual(self.logistics.replenishment_lines(order)[0]["allocated_quantity"], 4)

    def test_received_unverified_stock_cannot_be_sold_or_partially_mutate(self):
        _, (package,) = self.shipment([3], "R-PEND")
        self.logistics.receive_package(package, True)
        before = self.effects()
        with self.assertRaisesRegex(ValueError, "Stock insuficiente"):
            self.try_sale(1)
        self.assertEqual(self.effects(), before)
        self.assertEqual(self.balance(), (0, 3))

    def test_rejected_package_cannot_be_sold(self):
        _, (package,) = self.shipment([3], "R-REJ")
        self.logistics.receive_package(package, False)
        before = self.effects()
        with self.assertRaisesRegex(ValueError, "Stock insuficiente"):
            self.try_sale(1)
        self.assertEqual(self.effects(), before)
        self.assertEqual(self.balance(), (0, 0))

    def test_mixed_note_only_verified_package_quantity_is_sellable(self):
        note, (verified, rejected) = self.shipment([2, 4], "R-MIX")
        self.logistics.receive_package(verified, True)
        self.logistics.verify_package(verified)
        self.logistics.receive_package(rejected, False)
        self.assertEqual(self.balance(), (2, 0))
        self.logistics.verify_delivery_note(note)
        with connect(self.db) as conn:
            self.assertEqual(conn.execute("SELECT status FROM delivery_notes WHERE id=?", (note,)).fetchone()[0], "Parcialmente rechazado")
        self.assertEqual(self.balance(), (2, 0))
        before = self.effects()
        with self.assertRaisesRegex(ValueError, "Stock insuficiente"):
            self.try_sale(3)
        self.assertEqual(self.effects(), before)
        self.assertEqual(self.balance(), (2, 0))
        self.try_sale(2)
        self.assertEqual(self.balance(), (0, 0))


if __name__ == "__main__":
    unittest.main()
