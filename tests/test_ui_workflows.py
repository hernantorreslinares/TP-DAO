"""Eventos Flet con SQLite temporal: navegación, cobros y avisos."""
import asyncio
import gc
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch, AsyncMock
from types import SimpleNamespace

sys.path.append(str(Path(__file__).resolve().parents[1]/'.deps'))
try:
    from inventario.ui_flet import InventoryFletApp
except ImportError:
    InventoryFletApp=None
from inventario.database import initialize_database
from inventario.services import InventoryService


class Page:
    def __init__(self): self.overlay=[]; self.controls=[]; self.width=1280; self.tasks=[]
    def add(self,c): self.controls.append(c)
    def update(self): pass
    def open(self,c): pass
    def close(self,c): pass
    def run_task(self,fn,*args): self.tasks.append((fn,args))


def walk(c):
    yield c
    for attr in ('controls','rows','cells'):
        for child in getattr(c,attr,None) or []: yield from walk(child)
    child=getattr(c,'content',None)
    if child is not None: yield from walk(child)


@unittest.skipIf(InventoryFletApp is None,'Flet no instalado')
class UIWorkflows(unittest.TestCase):
    def setUp(self):
        self.folder=tempfile.TemporaryDirectory()
        self.path=Path(self.folder.name)/'ui.sqlite3';initialize_database(self.path)
        inv=InventoryService(self.path);inv.create_location('CD','CD');loc=inv.create_location('Local','LOCAL')
        cat=inv.create_category('Cat');self.product=inv.create_product('SKU','Producto',cat,19600,10000,0)
        order=inv.create_replenishment(loc,[(self.product,10)]);self.note=inv.create_delivery_note(order,'R')
        package=inv.create_package(self.note,'B');inv.add_package_line(package,inv.replenishment_lines(order)[0]['id'],10)
        inv.seal_package(package,'P');inv.dispatch_package(package);inv.receive_package(package,True)
        inv.verify_package(package);inv.verify_delivery_note(self.note)
        self.page=Page();self.app=InventoryFletApp(self.page,self.path);self.root=self.app.root

    def tearDown(self):
        gc.collect()
        self.folder.cleanup()
    def field(self,label): return next(c for c in walk(self.app.section_wrapper) if getattr(c,'label',None)==label)
    def click(self,text): next(c for c in walk(self.app.section_wrapper) if getattr(c,'text',None)==text).on_click(None)

    def test_cart_accumulates_checkout_change_and_history_is_explicit(self):
        self.app.navigate('sales')
        self.assertFalse(any(getattr(c,'text',None)=='Registrar venta y emitir comprobante' for c in walk(self.app.section_wrapper)))
        for _ in range(2):
            self.field('Cantidad').value='1';self.click('Agregar producto')
        self.assertEqual(self.app.cart[0].quantity,2)
        self.click('Continuar al cobro')
        self.assertTrue(self.field('Importe ($)').visible)
        self.field('Importe ($)').value='400';self.click('Agregar pago')
        self.click('Registrar venta y emitir comprobante')
        self.assertEqual(self.app.sale_view,'history');self.assertIsNone(self.app.selected_sale)
        self.assertIn('$8,00',self.app.feedback[1])
        self.assertEqual(self.app.sales.sales()[0]['total_cents'],39200)
        self.assertIs(self.app.root,self.root)

    def test_electronic_payment_has_no_amount_or_reference(self):
        self.app.navigate('sales');self.field('Cantidad').value='1';self.click('Agregar producto');self.click('Continuar al cobro')
        method=self.field('Medio de pago');method.value='DEBITO';method.on_change(None)
        self.assertFalse(self.field('Importe ($)').visible)
        self.assertFalse(any(getattr(c,'label',None)=='Referencia' for c in walk(self.app.section_wrapper)))
        self.assertNotIn('OTRO',[o.key for o in method.options])
        self.click('Agregar pago');self.assertEqual(self.app.payments[0].amount_cents,19600)

    def test_feedback_expires_and_resize_preserves_shell(self):
        self.app.notice('Prueba','Mensaje')
        fn,args=self.page.tasks[-1]
        with patch('inventario.ui_flet.asyncio.sleep',new_callable=AsyncMock) as sleep:
            asyncio.run(fn(*args));sleep.assert_awaited_once_with(5)
        self.assertIsNone(self.app.feedback);self.assertFalse(self.app.feedback_bar.visible)
        for width in (320,800,1280):
            self.page.width=width;self.app._on_resized(None)
            self.assertIs(self.app.root,self.root)
            self.assertTrue(self.app.mobile_bar.visible)
            self.assertEqual(len(self.app.nav_items),12)

    def test_only_prepared_note_is_selectable_and_refund_loads_on_change(self):
        self.app.navigate('notes')
        selected=[c for c in walk(self.app.section_wrapper) if getattr(c,'text',None)=='Seleccionar']
        self.assertTrue(selected[0].disabled)
        self.app.navigate('refunds')
        self.assertFalse(any(getattr(c,'text',None)=='Cargar detalles' for c in walk(self.app.section_wrapper)))

    def test_narrow_forms_and_tables_change_layout_and_restore(self):
        self.app.navigate('products')
        next(c for c in walk(self.app.section_wrapper) if getattr(c,'text',None)=='Nuevo producto').on_click(None)
        self.field('Producto').value='Borrador conservado'
        self.page.width=420;self.app._on_resized(None)
        self.assertLess(self.field('Producto').width,420)
        self.assertGreater(self.field('Producto').width,300)
        table=next(c for c in walk(self.app.section_wrapper) if hasattr(c,'_table_views'))
        self.assertFalse(table._table_views[0].visible)
        self.assertTrue(table._table_views[1].visible)
        self.page.width=1400;self.app._on_resized(None)
        self.assertTrue(table._table_views[0].visible)
        self.assertFalse(table._table_views[1].visible)
        self.assertEqual(self.field('Producto').value,'Borrador conservado')

    def test_table_paginates_ten_and_preserves_shell(self):
        from inventario.ui_flet import data_table
        table=data_table([('id','ID')],[{'id':i} for i in range(1,23)])
        table.update=lambda:None
        grid=table._table_views[0].controls[0]
        self.assertEqual(len(grid.rows),10)
        next(c for c in walk(table) if getattr(c,'text',None)=='Siguiente').on_click(None)
        self.assertEqual(table._page,2)
        self.assertEqual(table._table_views[0].controls[0].rows[0].cells[0].content.value,'11')
        next(c for c in walk(table) if getattr(c,'text',None)=='Siguiente').on_click(None)
        self.assertEqual(table._page,3)
        self.assertEqual(len(table._table_views[0].controls[0].rows),2)
        next(c for c in walk(table) if getattr(c,'text',None)=='Anterior').on_click(None)
        self.assertEqual(table._page,2)

    def test_resize_uses_event_width_even_if_page_width_is_stale(self):
        self.app.navigate('products')
        next(c for c in walk(self.app.section_wrapper) if getattr(c,'text',None)=='Nuevo producto').on_click(None)
        self.page.width=1400
        self.app._on_resized(SimpleNamespace(width=400))
        self.assertLess(self.field('Producto').width,400)
        table=next(c for c in walk(self.app.section_wrapper) if hasattr(c,'_table_views'))
        self.assertTrue(table._table_views[1].visible)
        self.app.nav_items['dashboard'].on_click(None)
        self.assertEqual(self.app.section,'dashboard')
        self.assertIs(self.app.root,self.root)

    def test_replenishment_detail_is_beside_selected_order_with_three_columns(self):
        import flet as ft
        from inventario.ui_flet import PALE
        inv=InventoryService(self.path)
        local=next(r['id'] for r in inv.locations() if r['location_type']=='LOCAL')
        first=inv.create_replenishment(local,[(self.product,2)])
        second=inv.create_replenishment(local,[(self.product,3)])
        self.app.navigate('replenishments')
        self.app._pick_replenishment({'id':first})
        split=next(c for c in walk(self.app.section_wrapper) if getattr(c,'_replenishment_split',False))
        self.assertIsInstance(split,ft.Row)
        self.assertFalse(split.wrap)
        orders,detail=split.controls
        self.assertIn(f'#{first}',detail.content.controls[0].value)
        tables=[c for c in walk(detail) if isinstance(c,ft.DataTable)]
        self.assertEqual([c.label.value for c in tables[0].columns],['Código','Producto','Solicitado'])
        self.assertEqual(tables[0].rows[0].cells[2].content.value,'2')
        selected=next(row for c in walk(orders) if isinstance(c,ft.DataTable)
                      for row in c.rows if row.cells[0].content.value==str(first))
        self.assertEqual(selected.color,PALE)
        self.assertEqual(selected.cells[-1].content.text,'Seleccionada')
        self.app._pick_replenishment({'id':second})
        split=next(c for c in walk(self.app.section_wrapper) if getattr(c,'_replenishment_split',False))
        self.assertIn(f'#{second}',split.controls[1].content.controls[0].value)
        self.page.width=420;self.app._on_resized(None)
        self.assertTrue(split.wrap)
        self.assertEqual(split.controls[0].width,split.controls[1].width)
        self.page.width=1400;self.app._on_resized(None)
        self.assertFalse(split.wrap)
        self.assertIs(self.app.root,self.root)

    def test_selected_order_is_highlighted_on_its_page(self):
        from inventario.ui_flet import data_table,PALE
        table=data_table([('id','ID')],[{'id':i} for i in range(1,10)],selected_id=1)
        rows=table._table_views[0].controls[0].rows
        self.assertEqual([row.cells[0].content.value for row in rows],[str(i) for i in range(1,10)])
        self.assertEqual(rows[0].color,PALE)

    def test_package_selection_opens_exclusive_detail_and_back_highlights_row(self):
        import flet as ft
        from inventario.ui_flet import PALE
        self.app.navigate('packages')
        table=next(c for c in walk(self.app.section_wrapper) if isinstance(c,ft.DataTable))
        package_id=int(table.rows[0].cells[0].content.value)
        table.rows[0].cells[-1].content.on_click(None)
        self.assertEqual(self.app.package_view,'detail')
        self.assertEqual(self.app.selected_package,package_id)
        text=[getattr(c,'value',None) for c in walk(self.app.section_wrapper)]
        self.assertNotIn('Nuevo bulto',text)
        self.assertNotIn('Bultos y control por precinto',text)
        self.assertIn('Bulto seleccionado: B',text)
        back=next(c for c in walk(self.app.section_wrapper) if getattr(c,'text',None)=='Volver a bultos')
        self.assertEqual(back.icon,ft.Icons.ARROW_BACK)
        back.on_click(None)
        self.assertEqual(self.app.package_view,'list')
        table=next(c for c in walk(self.app.section_wrapper) if isinstance(c,ft.DataTable))
        row=next(r for r in table.rows if r.cells[0].content.value==str(package_id))
        self.assertEqual(row.color,PALE)
        self.assertEqual(row.cells[-1].content.text,'Seleccionada')
        self.assertFalse(any(getattr(c,'text',None)=='Verificar' for c in walk(self.app.section_wrapper)))
        self.assertIs(self.app.root,self.root)

    def test_package_actions_stay_in_detail_and_another_package_opens_its_own_content(self):
        import flet as ft
        inv=InventoryService(self.path)
        loc=next(r['id'] for r in inv.locations() if r['location_type']=='LOCAL')
        order=inv.create_replenishment(loc,[(self.product,5)])
        note=inv.create_delivery_note(order,'R-DETALLE')
        first=inv.create_package(note,'B-PRIMERO')
        second=inv.create_package(note,'B-SEGUNDO')
        self.app.navigate('packages')
        self.app._pick_package({'id':first})
        self.field('Cantidad').value='2';self.click('Agregar contenido')
        self.assertEqual(self.app.package_view,'detail')
        self.assertEqual(inv.package_lines(first)[0]['quantity'],2)
        self.field('Código de precinto').value='SELLO-DETALLE';self.click('Precintar')
        self.assertEqual(self.app.selected_package,first)
        self.assertEqual(self.app.package_view,'detail')
        self.assertEqual(next(r['status'] for r in inv.packages() if r['id']==first),'Precintado')
        self.click('Volver a bultos')
        table=next(c for c in walk(self.app.section_wrapper) if isinstance(c,ft.DataTable))
        row=next(r for r in table.rows if r.cells[0].content.value==str(second))
        row.cells[-1].content.on_click(None)
        self.assertEqual(self.app.selected_package,second)
        self.assertIn('Bulto seleccionado: B-SEGUNDO',[getattr(c,'value',None) for c in walk(self.app.section_wrapper)])
        self.assertEqual(inv.package_lines(second),[])

    def test_package_shortcut_and_menu_do_not_bypass_list_selection(self):
        package=self.app.inventory.packages()[0]
        self.app._open_package(package)
        self.assertEqual(self.app.section,'packages')
        self.assertEqual(self.app.package_view,'list')
        self.assertFalse(any(getattr(c,'text',None)=='Volver a bultos' for c in walk(self.app.section_wrapper)))
        self.app._pick_package(package)
        self.app.navigate('dashboard')
        self.app.navigate('packages')
        self.assertEqual(self.app.package_view,'list')
        self.assertIsNone(self.app.selected_package)

    def test_package_content_and_history_follow_operations_and_share_desktop_width(self):
        import flet as ft
        package=self.app.inventory.packages()[0]
        self.app.navigate('packages')
        self.app._pick_package(package)
        body=self.app.section_wrapper.content
        overview=next(c for c in body.controls if getattr(c,'_package_overview',False))
        self.assertEqual(body.controls.index(overview),3)
        self.assertFalse(overview.wrap)
        self.assertEqual([c.content.controls[0].value for c in overview.controls],
                         ['Contenido del bulto','Historial del bulto'])
        content=next(c for c in walk(overview.controls[0]) if isinstance(c,ft.DataTable))
        self.assertEqual(content.rows[0].cells[1].content.value,'10')
        history=next(c for c in walk(overview.controls[1]) if isinstance(c,ft.DataTable))
        self.assertEqual(len(history.rows),5)
        self.assertEqual(body.controls[2].content.controls[0].value,'Operaciones del bulto')
        self.assertFalse(any(getattr(c,'value',None)=='Avance de la reposición' for c in walk(body)))
        self.assertGreater(overview.controls[1].width,overview.controls[0].width)
        self.page.width=420;self.app._on_resized(None)
        self.assertFalse(overview.wrap)
        self.assertEqual(overview.scroll,ft.ScrollMode.AUTO)
        self.assertGreater(sum(c.width for c in overview.controls),self.page.width)
        for card in overview.controls:
            table=next(c for c in walk(card) if hasattr(c,'_table_views'))
            self.assertTrue(table._table_views[0].visible)
        self.assertEqual(self.app.selected_package,package['id'])
        self.app._toggle_sidebar()
        self.assertFalse(overview.wrap)
        self.page.width=1400;self.app._on_resized(None)
        self.assertFalse(overview.wrap)
        self.assertIs(self.app.root,self.root)

    def test_dashboard_has_three_views_four_kpis_and_persistent_filters(self):
        import flet as ft
        self.app.navigate('dashboard')
        fn,args=self.page.tasks[-1]
        asyncio.run(fn(*args))
        controls=list(walk(self.app.main_content))
        text=[getattr(c,'value',None) for c in controls]
        for label in ('Ventas netas','Margen bruto estimado','Productos con stock crítico','Bultos pendientes'):
            self.assertIn(label,text)
        view=self.app.dashboard_view
        view.period.value='week';view.refresh()
        self.app.navigate('products');self.app.navigate('dashboard')
        self.assertIs(self.app.root,self.root)
        self.assertEqual(view.period.value,'week')
        fn,args=self.page.tasks[-1];asyncio.run(fn(*args))
        for section in ('general','inventory','logistics'):
            view.show(section)
            for width in (320,800,1400):
                self.app._on_resized(SimpleNamespace(width=width))
                self.assertIs(self.app.root,self.root)
        self.assertTrue(any(isinstance(c,ft.DataTable) for c in walk(view.body)))

    def test_dashboard_ignores_late_response_after_leaving(self):
        view=self.app.dashboard_view
        fn,args=self.page.tasks[-1]
        self.app.navigate('products')
        asyncio.run(fn(*args))
        self.assertIsNone(view.data)
        self.assertEqual(self.app.section,'products')

    def test_dashboard_suggestion_is_a_draft_until_confirmation(self):
        inv=InventoryService(self.path)
        product=next(r for r in inv.products() if r['id']==self.product)
        inv.update_product(self.product,product['code'],product['name'],product['category_id'],19600,10000,15)
        before=len(inv.replenishments())
        local=next(r['id'] for r in inv.locations() if r['location_type']=='LOCAL')
        self.app.dashboard_view._prepare(local)
        self.assertEqual(self.app.section,'replenishments')
        self.assertEqual(self.app.order_lines,[(self.product,5)])
        self.assertEqual(len(inv.replenishments()),before)
        self.click('Crear reposición')
        self.assertEqual(len(inv.replenishments()),before+1)
        self.assertIsNone(self.app.suggested_stock_token)

    def test_package_selector_explains_when_no_notes_are_available(self):
        self.app.navigate('packages')
        field=self.field('Remito')
        self.assertEqual(field.hint_text,'No hay remitos disponibles')
        self.assertTrue(field.disabled)
        self.assertTrue(next(c for c in walk(self.app.section_wrapper)
                             if getattr(c,'text',None)=='Crear bulto').disabled)
        inv=InventoryService(self.path)
        local=next(r['id'] for r in inv.locations() if r['location_type']=='LOCAL')
        order=inv.create_replenishment(local,[(self.product,2)])
        note=inv.create_delivery_note(order,'REM-DISPONIBLE')
        self.app.render()
        self.assertFalse(self.field('Remito').disabled)
        self.assertEqual(self.field('Remito').value,str(note))

    def test_sidebar_pushes_content_and_preserves_product_draft(self):
        self.app.navigate('products')
        next(c for c in walk(self.app.section_wrapper) if getattr(c,'text',None)=='Nuevo producto').on_click(None)
        field=self.field('Producto');field.value='Sin perder el formulario'
        body=self.app.root.controls[1]
        self.assertIs(body.controls[0],self.app.sidebar)
        self.assertIs(body.controls[1],self.app.main_content)
        self.assertFalse(self.app.sidebar.visible)
        self.app.navigation_menu.on_click(None)
        self.assertTrue(self.app.sidebar.visible)
        self.assertEqual(self.app.sidebar.width,248)
        self.assertIs(self.field('Producto'),field)
        self.assertEqual(field.value,'Sin perder el formulario')
        self.assertEqual(list(self.app.nav_items),['dashboard','replenishments','notes','packages',
            'sales','refunds','locations','categories','suppliers','products','stock','reports'])
        labels=[getattr(c,'value',None) for c in walk(self.app.sidebar)]
        self.assertIn('Pedidos',labels);self.assertIn('Ventas',labels);self.assertIn('Venta',labels)
        self.app._on_resized(SimpleNamespace(width=420))
        self.assertLess(self.app.sidebar.width,420)
        self.assertLess(self.field('Producto').width,420-self.app.sidebar.width)
        self.app._toggle_sidebar()
        self.assertFalse(self.app.sidebar.visible)
        self.assertEqual(self.app.sidebar.width,0)
        self.assertEqual(self.field('Producto').value,'Sin perder el formulario')
        self.app.nav_items['packages'].on_click(None)
        self.assertEqual(self.app.section,'packages')
        self.assertEqual(self.app.package_view,'list')
        self.assertIs(self.app.root,self.root)

    def test_verify_button_releases_stock_without_a_remito_action(self):
        inv=InventoryService(self.path)
        loc=next(r['id'] for r in inv.locations() if r['location_type']=='LOCAL')
        order=inv.create_replenishment(loc,[(self.product,2)])
        note=inv.create_delivery_note(order,'R-UN-PASO')
        package=inv.create_package(note,'B-UN-PASO')
        inv.add_package_line(package,inv.replenishment_lines(order)[0]['id'],2)
        inv.seal_package(package,'S-UN-PASO');inv.dispatch_package(package);inv.receive_package(package,True)
        self.app.navigate('packages');self.app._pick_package({'id':package})
        self.click('Verificar')
        self.assertEqual(inv.stock(self.product,loc)[0]['available_quantity'],12)
        self.assertIn('productos disponibles',self.app.feedback[1])
        self.assertTrue(next(c for c in walk(self.app.section_wrapper) if getattr(c,'text',None)=='Verificar').disabled)
        self.app.navigate('notes')
        self.assertFalse(any(str(getattr(c,'text','')).startswith('Controlar remito') for c in walk(self.app.section_wrapper)))
