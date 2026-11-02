"""Regresiones de las reglas obligatorias de logística y catálogo."""

import shutil
import sqlite3
import tempfile
import unittest
from pathlib import Path

from inventario.amount_format import format_money_input, group_digits, money_to_cents, parse_grouped_int
from inventario.database import connect, initialize_database
from inventario.domain import PaymentInput, SaleLineInput
from inventario.sales_service import SalesService
from inventario.services import InventoryService


class AuditRegressions(unittest.TestCase):
    def setUp(self):
        self.folder = Path(tempfile.mkdtemp(prefix="tp-regresion-"))
        self.path = self.folder / "db.sqlite3"
        initialize_database(self.path)
        self.inv = InventoryService(self.path)
        self.sales = SalesService(self.path)
        self.inv.create_location("CD", "CD")
        self.local = self.inv.create_location("Local", "LOCAL")
        self.cat = self.inv.create_category("Categoría")
        self.product = self.inv.create_product("SKU", "Producto", self.cat, 1000, 400, 1)

    def tearDown(self):
        shutil.rmtree(self.folder, ignore_errors=True)

    def order(self, amount=5):
        oid = self.inv.create_replenishment(self.local, [(self.product, amount)])
        self.assertEqual(self.inv.replenishments()[0]["status"], "BORRADOR")
        line = self.inv.replenishment_lines(oid)[0]["id"]
        note = self.inv.create_delivery_note(oid, f"R-{oid}")
        self.assertEqual(self.inv.replenishments()[0]["status"], "PREPARANDO")
        return oid, line, note

    def package(self, note, line, amount, name):
        package = self.inv.create_package(note, name)
        self.inv.add_package_line(package, line, amount)
        self.inv.seal_package(package, f"P-{name}")
        return package

    def dispatch_receive(self, package, intact=True):
        self.inv.dispatch_package(package)
        self.inv.receive_package(package, intact)

    def balance(self):
        rows = self.inv.stock(self.product, self.local)
        return (rows[0]["available_quantity"], rows[0]["pending_quantity"]) if rows else (0, 0)

    def test_automatic_document_check_and_mixed_partial_redelivery(self):
        order, line, note = self.order(5)
        accepted = self.package(note, line, 2, "B-1")
        rejected = self.package(note, line, 3, "B-2")
        self.dispatch_receive(accepted)
        with connect(self.path) as db:
            with self.assertRaises(sqlite3.IntegrityError):
                db.execute("UPDATE package_lines SET quantity=1 WHERE package_id=?",(rejected,))
        self.inv.verify_package(accepted)
        self.assertEqual(self.balance(), (2, 0))
        self.assertEqual(next(r['document_status'] for r in self.inv.delivery_notes() if r['id']==note),'Verificado')
        self.dispatch_receive(rejected, False)
        self.assertEqual(self.inv.replenishment_lines(order)[0]["allocated_quantity"], 2)
        self.assertEqual(self.inv.replenishments()[0]["status"], "DESPACHADA")
        self.inv.verify_delivery_note(note)
        self.assertEqual(self.balance(), (2, 0))
        self.inv.verify_delivery_note(note)  # Compatibilidad sin duplicar stock.
        with self.assertRaises(sqlite3.IntegrityError):
            self.inv.create_package(note, "B-3")
        later = self.inv.create_delivery_note(order, "R-LATER")
        replacement = self.package(later, line, 3, "B-LATER")
        self.dispatch_receive(replacement)
        self.inv.verify_package(replacement)
        self.inv.verify_delivery_note(later)
        self.assertEqual(self.balance(), (5, 0))
        self.assertEqual(self.inv.replenishments()[0]["status"], "CERRADA")
        with connect(self.path) as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM inventory_movements WHERE operation_type='RECEPCION_VERIFICADA'").fetchone()[0], 2)

    def test_package_content_membership_integrity_and_empty_seal(self):
        _, line, note = self.order()
        other_order, other_line, _ = self.order()
        package = self.inv.create_package(note, "B-CONTENT")
        with self.assertRaises(ValueError):
            self.inv.seal_package(package, "P-EMPTY")
        with self.assertRaises(ValueError):
            self.inv.add_package_line(package, other_line, 1)
        for amount in (0, -1, 1.5, True):
            with self.assertRaises(ValueError):
                self.inv.add_package_line(package, line, amount)
        self.inv.add_package_line(package, line, 2)
        self.inv.seal_package(package, "P-CONTENT")
        with self.assertRaises(ValueError):
            self.inv.add_package_line(package, line, 1)
        with connect(self.path) as db:
            with self.assertRaises(sqlite3.IntegrityError):
                db.execute("UPDATE package_lines SET quantity=3 WHERE package_id=?", (package,))
            with self.assertRaises(sqlite3.IntegrityError):
                db.execute("INSERT INTO package_lines(package_id,replenishment_line_id,quantity) VALUES (?,?,?)", (package, other_line, 1))
        self.assertEqual(self.inv.package_lines(package)[0]["quantity"], 2)

    def test_manifest_cannot_dispatch_while_a_sibling_is_empty(self):
        _, line, note = self.order(3)
        first = self.package(note,line,2,"B-MAN-1")
        second = self.inv.create_package(note,"B-MAN-2")
        with self.assertRaisesRegex(ValueError,"Precintá todos"):
            self.inv.dispatch_package(first)
        self.assertEqual(next(p for p in self.inv.packages() if p["id"]==first)["status"],"Precintado")
        self.inv.add_package_line(second,line,1)
        self.inv.seal_package(second,"P-MAN-2")
        self.inv.dispatch_package(first)
        with self.assertRaises(ValueError):
            self.inv.add_package_line(second,line,1)

    def test_supplier_cuit_and_inactive_creation(self):
        first = self.inv.create_supplier("30-12345678-9", "Primero", active=False)
        with self.assertRaises(sqlite3.IntegrityError):
            self.inv.create_supplier("30.12345678 9", "Duplicado")
        self.assertEqual(self.inv.suppliers()[0]["tax_id"], "30123456789")
        self.assertEqual(self.inv.suppliers()[0]["active"], 0)
        local = self.inv.create_location("Inactivo", "LOCAL", active=False)
        product = self.inv.create_product("INACTIVO", "Otro", self.cat, 100, 50, 0, active=False)
        self.assertEqual(next(row for row in self.inv.locations() if row["id"] == local)["active"], 0)
        self.assertEqual(next(row for row in self.inv.products() if row["id"] == product)["active"], 0)

    def test_migration_rejects_cuit_collision_without_merging(self):
        with connect(self.path) as db:
            db.execute("DROP INDEX suppliers_tax_id_canonical")
            db.execute("INSERT INTO suppliers(tax_id,name) VALUES ('30-12345678-9','Uno'),('30123456789','Dos')")
        with self.assertRaisesRegex(ValueError, "CUIT duplicado"):
            initialize_database(self.path)
        with connect(self.path) as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM suppliers").fetchone()[0], 2)

    def test_negative_input_keeps_sign_and_is_rejected(self):
        self.assertEqual(group_digits("-1234"), "-1.234")
        self.assertEqual(format_money_input("-1234,50"), "-1.234,50")
        with self.assertRaises(ValueError):
            parse_grouped_int("-1.234", "Cantidad")
        with self.assertRaises(ValueError):
            money_to_cents("-1.234,50", "Pago")


if __name__ == "__main__":
    unittest.main()
