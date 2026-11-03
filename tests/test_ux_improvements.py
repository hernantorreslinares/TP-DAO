import tempfile
import gc
import unittest
from datetime import timedelta
from pathlib import Path

from inventario.database import connect,initialize_database
from inventario.services import InventoryService
from inventario.reporting import ReportService
from inventario.date_format import business_today,historical_range


class UXImprovements(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.db=Path(self.tmp.name)/'db.sqlite3'
        initialize_database(self.db)
        self.service=InventoryService(self.db)
        self.service.create_location('CD','CD')
        self.local=self.service.create_location('Local','LOCAL')
        self.category=self.service.create_category('Cat')

    def tearDown(self):
        gc.collect()
        self.tmp.cleanup()

    def test_product_code_unique_ignoring_case_on_creation_and_edit(self):
        a=self.service.create_product('AbC123','Uno',self.category,100,50,1)
        b=self.service.create_product('OTRO','Dos',self.category,100,50,1)
        with self.assertRaises(Exception): self.service.create_product('abc123','Repetido',self.category,100,50,1)
        with self.assertRaises(Exception): self.service.update_product(b,'ABC123','Dos',self.category,100,50,1)
        self.assertEqual([r['code'] for r in self.service.products()],['AbC123','OTRO'])

    def test_existing_code_collision_stops_migration_without_merging(self):
        self.service.create_product('SKU','Uno',self.category,100,50,1)
        with connect(self.db) as db:
            db.execute('DROP INDEX products_code_casefold')
            db.execute("INSERT INTO products(code,name,category_id,price_cents,reference_cost_cents) VALUES ('sku','Dos',?,100,50)",(self.category,))
        with self.assertRaisesRegex(ValueError,'Códigos de producto duplicados'):
            initialize_database(self.db)
        with connect(self.db) as db:
            self.assertEqual(db.execute('SELECT count(*) FROM products').fetchone()[0],2)

    def test_supplier_search_and_missing_cuit(self):
        sid=self.service.create_supplier('20-12345678-9','Proveedor Norte')
        self.assertEqual(self.service.find_supplier('12345678')[0]['id'],sid)
        self.assertEqual(self.service.find_supplier(str(sid))[0]['id'],sid)
        self.assertEqual(self.service.find_supplier('norte')[0]['id'],sid)
        self.assertEqual(self.service.resolve_supplier_cuits(['20123456789']),[sid])
        with self.assertRaisesRegex(ValueError,'No se encontró proveedor'):
            self.service.resolve_supplier_cuits(['99999999999'])

    def test_operational_stock_excludes_inactive_but_history_keeps_it(self):
        p=self.service.create_product('SKU','Producto',self.category,100,50,1)
        self.assertEqual(len(self.service.operational_stock()),1)
        self.service.update_product(p,'SKU','Producto',self.category,100,50,1,False)
        self.assertEqual(self.service.operational_stock(),[])
        self.assertEqual(len(ReportService(self.db).stock_levels()),1)
        self.service.update_location(self.local,'Local',active=False)
        self.assertEqual(self.service.operational_stock(),[])
        self.assertEqual(len(ReportService(self.db).stock_levels()),1)

    def test_historical_dates_require_order_and_no_future(self):
        tomorrow=(business_today()+timedelta(days=1)).strftime('%d-%m-%Y')
        today=business_today().strftime('%d-%m-%Y')
        with self.assertRaisesRegex(ValueError,'Desde'):
            historical_range('',today)
        with self.assertRaisesRegex(ValueError,'Hasta'):
            historical_range(today,'')
        with self.assertRaisesRegex(ValueError,'futuras'):
            historical_range(today,tomorrow)
        self.assertEqual(historical_range(today,today),(business_today().isoformat(),)*2)


if __name__=='__main__': unittest.main()
