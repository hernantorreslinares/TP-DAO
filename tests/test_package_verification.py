"""Verificación en un paso: stock inmediato, consistencia y compatibilidad."""
import gc
import sqlite3
import tempfile
import unittest
from pathlib import Path
from inventario.database import initialize_database,connect
from inventario.services import InventoryService

class PackageVerificationTests(unittest.TestCase):
    def setUp(self):
        self.folder=tempfile.TemporaryDirectory()
        self.path=Path(self.folder.name)/'test.sqlite3'
        initialize_database(self.path)
        self.inv=InventoryService(self.path)
        self.inv.create_location('CD','CD');self.local=self.inv.create_location('Local','LOCAL')
        cat=self.inv.create_category('Cat')
        self.product=self.inv.create_product('P','Producto',cat,100,50,0)
        order=self.inv.create_replenishment(self.local,[(self.product,5)])
        self.note=self.inv.create_delivery_note(order,'R')
        line=self.inv.replenishment_lines(order)[0]['id']
        self.packages=[]
        for name,qty in [('B1',2),('B2',3)]:
            p=self.inv.create_package(self.note,name);self.inv.add_package_line(p,line,qty)
            self.inv.seal_package(p,'S-'+name);self.packages.append(p)
        for p in self.packages:self.inv.dispatch_package(p)
    def tearDown(self):
        gc.collect();self.folder.cleanup()
    def balance(self):
        r=self.inv.stock(self.product,self.local)
        return (r[0]['available_quantity'],r[0]['pending_quantity']) if r else (0,0)
    def test_each_package_releases_once_without_waiting_for_siblings(self):
        first,second=self.packages
        self.inv.receive_package(first,True);self.inv.verify_package(first)
        self.assertEqual(self.balance(),(2,0))
        note=self.inv.delivery_notes()[0]
        self.assertEqual((note['status'],note['document_status']),('En tránsito','Verificado'))
        self.inv.receive_package(second,True);self.inv.verify_package(second)
        self.assertEqual(self.balance(),(5,0))
        with self.assertRaises(ValueError):self.inv.verify_package(first)
        self.assertEqual(self.balance(),(5,0))
        with connect(self.path) as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM inventory_movements WHERE operation_type='RECEPCION_VERIFICADA'").fetchone()[0],2)
    def test_mixed_remito_does_not_enable_rejected_units(self):
        first,second=self.packages
        self.inv.receive_package(first,False)
        self.inv.receive_package(second,True);self.inv.verify_package(second)
        self.assertEqual(self.balance(),(3,0))
        self.assertEqual(self.inv.delivery_notes()[0]['status'],'Parcialmente rechazado')
        with self.assertRaises(ValueError):self.inv.verify_package(first)
    def test_all_rejected_finishes_document_automatically_without_stock(self):
        for package in self.packages:self.inv.receive_package(package,False)
        self.assertEqual(self.balance(),(0,0))
        note=self.inv.delivery_notes()[0]
        self.assertEqual((note['status'],note['document_status']),('Rechazado','Rechazado'))
    def test_failed_release_rolls_back_status_document_history_and_balance(self):
        first=self.packages[0];self.inv.receive_package(first,True)
        before=len(self.inv.package_history(first))
        with connect(self.path) as db:
            db.execute("CREATE TRIGGER fail_release BEFORE INSERT ON inventory_movements BEGIN SELECT RAISE(ABORT,'fallo controlado'); END")
        with self.assertRaises(sqlite3.IntegrityError):self.inv.verify_package(first)
        self.assertEqual(self.balance(),(0,2))
        self.assertEqual(len(self.inv.package_history(first)),before)
        self.assertEqual(self.inv.delivery_notes()[0]['document_status'],'Pendiente')
        self.assertEqual(next(p['status'] for p in self.inv.packages() if p['id']==first),'Recibido')
    def test_old_verified_package_can_finish_pending_release_without_new_event(self):
        first=self.packages[0];self.inv.receive_package(first,True)
        with connect(self.path) as db:db.execute("UPDATE packages SET status='Verificado' WHERE id=?",(first,))
        count=len(self.inv.package_history(first))
        self.assertTrue(self.inv.package_requires_release(first))
        self.inv.verify_package(first)
        self.assertEqual(self.balance(),(2,0))
        self.assertEqual(len(self.inv.package_history(first)),count)
        self.assertFalse(self.inv.package_requires_release(first))
        with self.assertRaises(ValueError):self.inv.verify_package(first)
