"""Guardas de la base comercial simulada."""

import tempfile
import unittest
from pathlib import Path

from inventario.database import demonstration_time, initialize_database
from inventario.services import InventoryService
from scripts.demo_catalog import products


class DemoCatalogTests(unittest.TestCase):
    def test_catalog_has_unique_products_and_traceable_price_kinds(self):
        items = products()
        self.assertEqual(100, len(items))
        self.assertEqual(10, len({item.category for item in items}))
        self.assertEqual(100, len({item.name.casefold() for item in items}))
        self.assertTrue(any(item.observed for item in items))
        self.assertTrue(any(not item.observed for item in items))
        self.assertTrue(all(item.price_pesos > 0 and item.source_url.startswith("https://") for item in items))

    def test_demo_clock_preserves_immutable_history_and_normal_clock(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)/"prueba_demo.sqlite3"
            initialize_database(path)
            service = InventoryService(path)
            with demonstration_time("2026-08-01 12:00:00"):
                service.create_location("CD", "CD")
                store = service.create_location("Local", "LOCAL")
                category = service.create_category("Almacén")
                product = service.create_product("SIM-TEST", "Arroz", category, 200000, 130000, 5)
                order = service.create_replenishment(store, [(product, 3)])
                note = service.create_delivery_note(order, "SIM-REM-TEST")
                package = service.create_package(note, "SIM-BUL-TEST")
                line = service.replenishment_lines(order)[0]
                service.add_package_line(package, line["id"], 3)
            with demonstration_time("2026-08-01 13:00:00"):
                service.seal_package(package, "SIM-PREC-TEST")
            history = service.package_history(package)
            self.assertEqual(["2026-08-01 12:00:00", "2026-08-01 13:00:00"],
                             [row["occurred_at"] for row in history])


if __name__ == "__main__":
    unittest.main()
