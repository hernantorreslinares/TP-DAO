"""Presentación local Flet. No accede a SQLite: usa los servicios existentes."""

from datetime import date, datetime
from pathlib import Path
import sqlite3
import asyncio

import flet as ft

from .domain import PaymentInput, RefundLineInput, SaleLineInput
from .amount_format import (format_cents, format_money_input, group_digits,
                            money_to_cents, parse_grouped_int)
from .date_format import parse_visible_date, historical_range, visible_date, business_today, business_date_utc, visible_business_datetime
from .reporting import (CSVExportStrategy, PDFExportStrategy, ReportService,
                        PAYMENT_METHOD_LABELS, report_display_value, report_field_label)
from .sales_service import SalesService, VALID_METHODS
from .services import InventoryService


BG = "#F4F7FB"
WHITE = "#FFFFFF"
INK = "#172B4D"
MUTED = "#718096"
ORANGE = "#3469D4"
PALE = "#EAF1FF"
LINE = "#DFE6EF"
GREEN = "#28794E"
RED = "#B33B3B"
SIDEBAR = "#172B4D"

SECTIONS = (
    ("Resumen", "dashboard"), ("Locales y CD", "locations"),
    ("Categorías", "categories"), ("Proveedores", "suppliers"),
    ("Productos", "products"), ("Existencias", "stock"),
    ("Reposiciones", "replenishments"), ("Remitos", "notes"),
    ("Bultos", "packages"), ("Ventas", "sales"),
    ("Devoluciones", "refunds"), ("Reportes", "reports"),
)

REPORT_FILE_NAMES = {
    "revenue": "ventas_e_ingresos", "product_margin": "productos_y_margen",
    "stock_levels": "existencias_y_minimos", "rejected_packages": "bultos_rechazados_y_mermas",
    "inventory_needs": "inventario_y_reposicion", "logistics_performance": "rendimiento_logistico",
}


def required_int(value, name, positive=False):
    result = parse_grouped_int(value, name)
    if result < (1 if positive else 0):
        raise ValueError(f"{name}: debe ser {'positivo' if positive else 'no negativo'}")
    return result


def selected(control, name):
    return required_int(control.value, name, True)


def text_input(label, value="", width=200):
    return ft.TextField(label=label, value=str(value if value is not None else ""), width=width,
                        dense=True, border_color=LINE, focused_border_color=ORANGE)


def number_input(label, value="", width=200):
    field = text_input(label, group_digits(value) if value != "" else "", width)
    def format_number(event):
        formatted = group_digits(event.control.value)
        if event.control.value != formatted:
            event.control.value = formatted
            event.control.update()
    field.on_change = format_number
    return field


def money_input(label, cents=None, width=200, draft=None):
    value = draft if draft is not None else format_cents(cents, False) if cents is not None else ""
    field = text_input(label, value, width)
    def format_amount(event):
        formatted = format_money_input(event.control.value)
        if event.control.value != formatted:
            event.control.value = formatted
            event.control.update()
    field.on_change = format_amount
    return field


def date_input(page, label, value=""):
    field = text_input(f"{label} DD-MM-AAAA", value, 190)
    def picked(event):
        if event.control.value:
            field.value = event.control.value.strftime("%d-%m-%Y")
            if field.on_change:
                field.on_change(None)
            page.update()
    picker = ft.DatePicker(
        date_picker_entry_mode=ft.DatePickerEntryMode.CALENDAR_ONLY,
        help_text=f"Seleccioná la fecha: {label.lower()}",
        confirm_text="Aceptar", cancel_text="Cancelar", on_change=picked,
        last_date=datetime.combine(business_today(),datetime.min.time()),
    )
    def open_calendar(event):
        try:
            iso = parse_visible_date(field.value)
            chosen = date.fromisoformat(iso) if iso else business_today()
        except ValueError:
            chosen = business_today()
        picker.value = datetime.combine(chosen, datetime.min.time())
        page.open(picker)
    control = ft.Row(spacing=2, controls=[field, ft.IconButton(
        icon=ft.Icons.CALENDAR_TODAY_OUTLINED, tooltip=f"Elegir fecha {label.lower()}",
        on_click=open_calendar)])
    control._date_field = field
    return field, control


def date_range_inputs(page, start_value="", end_value=""):
    start,start_control=date_input(page,"Desde",start_value)
    end,end_control=date_input(page,"Hasta",end_value)
    def changed(event=None):
        try: first=parse_visible_date(start.value)
        except ValueError: first=None
        end_control.disabled=not bool(first)
        if first and end.value:
            try: last=parse_visible_date(end.value)
            except ValueError: last=None
            if last and last<first: end.value=""
        if event is not None: page.update()
    start.on_change=changed
    changed()
    return start,start_control,end,end_control


ALL_OPTION_KEY = "__todos__"


def choices(label, rows, value=None, width=230, all_option=False, name_key="name"):
    opts = [ft.dropdown.Option(ALL_OPTION_KEY, "Todos")] if all_option else []
    opts += [ft.dropdown.Option(str(row["id"]), str(row[name_key])) for row in rows]
    keys = [option.key for option in opts]
    current = (ALL_OPTION_KEY if all_option and value in (None, "", ALL_OPTION_KEY)
               else str(value) if value is not None else (keys[0] if keys else None))
    if current not in keys: current = keys[0] if keys else None
    return ft.Dropdown(label=label, options=opts, value=current, width=width, dense=True,
                       enable_filter=True,enable_search=True,editable=True,hint_text="Buscar o seleccionar",
                       border_color=LINE, focused_border_color=ORANGE)


def optional_choice_value(control):
    return None if control.value in (None, "", ALL_OPTION_KEY) else control.value


def button(label, action, primary=False, disabled=False):
    cls = ft.ElevatedButton if primary else ft.OutlinedButton
    return cls(label, on_click=action, disabled=disabled,
               style=ft.ButtonStyle(color={ft.ControlState.DEFAULT: WHITE if primary else INK,
                                           ft.ControlState.DISABLED:'#8993A3'},
                                    bgcolor={ft.ControlState.DEFAULT:ORANGE if primary else WHITE,
                                             ft.ControlState.DISABLED:'#E5E7EB'}))


def heading(title, subtitle=""):
    return ft.Column(spacing=2, controls=[ft.Text(title, size=23, weight=ft.FontWeight.BOLD, color=INK),
                                          ft.Text(subtitle, size=12, color=MUTED)])


def panel(title, *controls):
    for control in controls:
        if isinstance(control, ft.Row):
            control.wrap = True
            control.run_spacing = 8
    return ft.Container(
        width=float("inf"), bgcolor=WHITE, border=ft.border.all(1, LINE), border_radius=14, padding=18,
        content=ft.Column(spacing=12, controls=[ft.Text(title, size=16, weight=ft.FontWeight.BOLD, color=INK), *controls]),
    )


def state_cell(value):
    value = "" if value is None else str(value)
    if value in ("Verificado", "Intacto", "En nivel", "Vendible", "Normal"):
        fg, bg = GREEN, "#E8F3E9"
    elif value in ("Rechazado", "Parcialmente rechazado", "Violado", "Bajo mínimo", "Dañado / merma", "Sin stock"):
        fg, bg = RED, "#FCEBE8"
    elif value in ("Recibido", "En tránsito", "Precintado", "Pendiente", "Cubierto por reposición pendiente"):
        fg, bg = "#82541C", "#FFF2DA"
    else:
        fg, bg = MUTED, BG
    return ft.Container(content=ft.Text(value, size=11, weight=ft.FontWeight.BOLD, color=fg),
                        bgcolor=bg, border_radius=8, padding=ft.padding.symmetric(5, 8))


def display_value(key, value):
    if key in ("occurred_at", "prepared_at", "dispatched_at", "received_at", "sealed_at"):
        return visible_business_datetime(value)
    if key == "condition":
        return {"VENDIBLE": "Vendible", "DANADO": "Dañado / merma"}.get(value, value)
    if key == "seal_check":
        return {"INTACTO": "Intacto", "VIOLADO": "Violado"}.get(value, value)
    return report_display_value(key, value)


def data_table(columns, rows, on_pick=None, state_columns=(), action_label="Seleccionar",
               money_columns=(), can_pick=None, _limit=True, selected_id=None):
    if _limit and rows:
        all_rows=list(rows)
        total=len(all_rows)
        result=data_table(columns,all_rows[:10],on_pick,state_columns,action_label,money_columns,can_pick,_limit=False,selected_id=selected_id)
        result._page=1
        result._page_count=(total+9)//10
        footer=ft.Row(wrap=True,spacing=12,controls=[])
        def go(delta):
            result._page=max(1,min(result._page_count,result._page+delta))
            subset=all_rows[(result._page-1)*10:result._page*10]
            is_mobile=result._table_views[1].visible
            built=data_table(columns,subset,on_pick,state_columns,action_label,money_columns,can_pick,_limit=False,selected_id=selected_id)
            result.content=built.content
            result._table_views=built._table_views
            result._table_views[0].visible=not is_mobile
            result._table_views[1].visible=is_mobile
            result._grid=built._grid
            result.content.controls.append(footer)
            update_footer()
            if hasattr(result,'_refresh_layout'): result._refresh_layout()
            result.update()
        def update_footer():
            first=(result._page-1)*10+1
            last=min(result._page*10,total)
            footer.controls=[ft.Text(f"Mostrando {first}–{last} de {total} registros · Página {result._page} de {result._page_count}",size=12,color=MUTED),
                button('Anterior',lambda e:go(-1),disabled=result._page==1),
                button('Siguiente',lambda e:go(1),disabled=result._page==result._page_count)]
        update_footer()
        result.content.controls.append(footer)
        return result
    if not rows:
        return ft.Container(
            width=float("inf"), padding=ft.padding.symmetric(28, 18),
            bgcolor="#F8FAFD", border_radius=10,
            content=ft.Column(horizontal_alignment=ft.CrossAxisAlignment.CENTER, spacing=7, controls=[
                ft.Icon(ft.Icons.INBOX_OUTLINED, size=28, color="#94A3B8"),
                ft.Text("Todavía no hay registros", size=14, weight=ft.FontWeight.BOLD, color=INK),
                ft.Text("Cuando cargues información, va a aparecer en esta lista.", size=12, color=MUTED),
            ]),
        )
    labels = [ft.DataColumn(ft.Text(label, weight=ft.FontWeight.BOLD, color=INK)) for _, label in columns]
    if on_pick: labels.append(ft.DataColumn(ft.Text("Acción", weight=ft.FontWeight.BOLD)))
    data_rows = []
    for row in rows:
        is_selected=selected_id is not None and row['id']==selected_id
        cells = []
        for key, _ in columns:
            raw = row[key] if isinstance(row, dict) or hasattr(row, "keys") else getattr(row, key)
            value = format_cents(raw) if key in money_columns and isinstance(raw, int) else display_value(key, raw)
            cells.append(ft.DataCell(state_cell(value) if key in state_columns else ft.Text("" if value is None else str(value), size=12, color=INK)))
        if on_pick:
            cells.append(ft.DataCell(ft.TextButton("Seleccionada" if is_selected else action_label, on_click=lambda e, r=row: on_pick(r),
                                                  disabled=can_pick is not None and not can_pick(row))))
        data_rows.append(ft.DataRow(cells=cells,color=PALE if is_selected else None))
    grid = ft.DataTable(columns=labels, rows=data_rows, heading_row_color="#F0F4FA",
                        data_row_min_height=44, data_row_max_height=56, column_spacing=24,
                        divider_thickness=0.6, border_radius=8)
    desktop=ft.Row(controls=[grid],scroll=ft.ScrollMode.AUTO)
    cards=[]
    for row in rows:
        is_selected=selected_id is not None and row['id']==selected_id
        fields=[]
        for key,label in columns:
            raw=row[key] if isinstance(row,dict) or hasattr(row,'keys') else getattr(row,key)
            value=format_cents(raw) if key in money_columns and isinstance(raw,int) else display_value(key,raw)
            fields.append(ft.Column(spacing=2,controls=[ft.Text(label,size=11,color=MUTED),
                state_cell(value) if key in state_columns else ft.Text('' if value is None else str(value),size=13,color=INK,selectable=True)]))
        if on_pick:
            fields.append(button("Seleccionada" if is_selected else action_label,lambda e,r=row:on_pick(r),
                                 disabled=can_pick is not None and not can_pick(row)))
        cards.append(ft.Container(bgcolor=PALE if is_selected else '#F8FAFD',padding=12,border_radius=8,border=ft.border.all(2 if is_selected else 1,ORANGE if is_selected else LINE),
                                  content=ft.Column(spacing=9,controls=fields)))
    mobile=ft.Column(visible=False,spacing=10,controls=cards,horizontal_alignment=ft.CrossAxisAlignment.STRETCH)
    result=ft.Container(width=float('inf'),content=ft.Column(controls=[desktop,mobile],horizontal_alignment=ft.CrossAxisAlignment.STRETCH))
    result._table_views=(desktop,mobile)
    result._grid=grid
    return result


class InventoryFletApp:
    def __init__(self, page, database_path=None):
        self.page = page
        self.inventory = InventoryService(database_path)
        self.sales = SalesService(database_path)
        self.reports = ReportService(database_path)
        self.dashboard_view = None
        self.suggested_stock_token = None
        self.section = "dashboard"
        self.edit_id = None
        self.catalog_form_open = {"locations": False, "suppliers": False, "products": False}
        self.product_drafts = {}
        self.product_form_fields = None
        self.product_form_target = None
        self.selected_package = None
        self.selected_package_line = None
        self.package_view = "list"
        self.selected_sale = None
        self.sale_view = 'cart'
        self.payment_method = 'EFECTIVO'
        self.feedback_generation = 0
        self.order_lines = []
        self.order_destination = None
        self.selected_replenishment = None
        self.preferred_order_id = None
        self.feedback = None
        self.feedback_bar = None
        self.cart = []
        self.sale_location = None
        self.cart_location = None
        self.payments = []
        self.refund_lines = []
        self.refund_filter = {}
        self.selected_refund = None
        self.selected_note = None
        self.report_rows = []
        self.report_has_run = False
        self.report_key = "revenue"
        self.report_filter = {}
        self.list_filters = {"locations":"1","suppliers":"1","products":"1"}
        self.search_terms = {"suppliers":"","products":""}
        self.export_format = "csv"
        self.root = None
        self.main_content = None
        self.nav_items = {}
        self.sidebar_open = False
        self._mounted = False
        self.current_dialog = None
        self.file_picker = ft.FilePicker(on_result=self._export_result)
        page.overlay.append(self.file_picker)
        page.title = "Ventas e inventario"
        page.bgcolor = BG
        page.padding = 0
        page.theme_mode = ft.ThemeMode.LIGHT
        page.on_resized = self._on_resized
        self.render()

    def notice(self, title, detail, error=False):
        self.feedback = (error, f"{title}: {detail}")
        self._update_feedback()

    def _close_dialog(self):
        if self.current_dialog is not None:
            self.page.close(self.current_dialog)
            self.current_dialog = None

    def execute(self, fn, success="Operación realizada"):
        try:
            result = fn()
            detail = f" · ID {result}" if isinstance(result, int) else f" · {result}" if isinstance(result, str) else ""
            self.feedback = (False, f"{success}{detail}")
            self.render()
        except (ValueError, sqlite3.IntegrityError, RuntimeError, OSError) as exc:
            message=str(exc)
            if isinstance(exc,sqlite3.IntegrityError):
                labels={'delivery_notes.number':'El número de remito ya existe',
                        'packages.identifier':'El identificador del bulto ya existe',
                        'packages.seal_code':'El código de precinto ya existe',
                        'products.code':'El código del producto ya existe',
                        'suppliers':'El CUIT del proveedor ya existe',
                        'categories.name':'La categoría ya existe'}
                message=next((v for k,v in labels.items() if k in message),
                             'No se pudo guardar: verificá los datos y los identificadores únicos')
            self.feedback = (True, message)
            self._update_feedback()

    def _update_feedback(self, update_page=True):
        if self.feedback_bar is None:
            return
        if self.feedback is None:
            self.feedback_bar.visible = False
        else:
            error, message = self.feedback
            color = RED if error else GREEN
            self.feedback_bar.bgcolor = "#FCEBE8" if error else "#E8F3E9"
            self.feedback_bar.content = ft.Column(spacing=4, controls=[
                ft.Row(spacing=8, controls=[
                    ft.Icon(ft.Icons.ERROR_OUTLINE if error else ft.Icons.CHECK_CIRCLE_OUTLINE, color=color, size=19),
                    ft.Text("Revisá los datos" if error else "Listo", color=color, size=13, weight=ft.FontWeight.BOLD),
                ]),
                ft.Text(message, color=color, size=13),
            ])
            self.feedback_bar.visible = True
            self.feedback_generation += 1
            if hasattr(self.page,'run_task'):
                self.page.run_task(self._expire_feedback,self.feedback_generation)
        if update_page:
            self.page.update()

    async def _expire_feedback(self,generation):
        await asyncio.sleep(5)
        if generation==self.feedback_generation:
            self.feedback=None
            self._update_feedback()

    def navigate(self, section, package_id=None, sale_id=None):
        self.sidebar_open=False
        if self.dashboard_view is not None:
            self.dashboard_view.generation += 1
        self._capture_product_draft()
        self.section = section
        self.edit_id = None
        self.selected_sale=sale_id
        self.selected_refund=None
        self.selected_package=package_id
        self.selected_package_line=None
        self.package_view="list"
        self.selected_replenishment=None
        if section=='sales': self.sale_view='history' if sale_id else 'cart'
        self.feedback = None
        self.render()

    def _capture_product_draft(self):
        if self.section == "products" and self.product_form_fields is not None:
            self.product_drafts[self.product_form_target] = {
                key: control.value for key, control in self.product_form_fields.items()
            }

    def render(self):
        self._capture_product_draft()
        locations = self.inventory.locations()
        local_rows = [r for r in locations if r["location_type"] == "LOCAL" and r["active"]]
        products = self.inventory.products() if self.section != "dashboard" else []
        levels = self.inventory.operational_stock() if self.section == "stock" else self.reports.stock_levels() if self.section != "dashboard" else []
        packages = self.inventory.packages() if self.section != "dashboard" else []
        self.context = {"locations": locations, "locals": local_rows, "products": products,
                        "levels": levels, "packages": packages}
        if self.root is None:
            self._build_shell()
        self._update_navigation()
        title = next(label for label, key in SECTIONS if key == self.section)
        if self.section=="packages" and self.package_view=="detail":
            current=next((p for p in packages if p["id"]==self.selected_package),None)
            if current:
                title=f"Bulto {current['identifier']}"
        self.header = ft.Container(width=float('inf'),bgcolor=WHITE, padding=ft.padding.symmetric(17, 28),
            content=ft.Row(wrap=True, alignment=ft.MainAxisAlignment.SPACE_BETWEEN, controls=[
                heading(title, self._section_subtitle()),
                ft.Container(bgcolor=BG, border_radius=9, padding=ft.padding.symmetric(8, 11),
                    content=ft.Row(spacing=7, controls=[
                        ft.Icon(ft.Icons.CALENDAR_TODAY_OUTLINED, size=15, color=MUTED),
                        ft.Text(business_today().strftime("%d-%m-%Y"), color=MUTED, size=12)]))]))
        self.feedback_bar = ft.Container(margin=ft.margin.symmetric(horizontal=24),padding=12,border_radius=10)
        self.main_content.controls = [self.header,self.feedback_bar,
            *self._section_controls()]
        self._apply_responsive_layout()
        self._update_feedback(update_page=False)
        if not self._mounted:
            self.page.add(self.root)
            self._mounted = True
        self.page.update()

    def _build_shell(self):
        self.main_content=ft.Column(expand=True,scroll=ft.ScrollMode.AUTO,spacing=15,
                                    horizontal_alignment=ft.CrossAxisAlignment.STRETCH)
        self.nav_title=ft.Text('Menú',color=WHITE,weight=ft.FontWeight.BOLD,size=14)
        self.navigation_menu=ft.Container(padding=10,border_radius=8,bgcolor='#29436B',
            on_click=lambda e:self._toggle_sidebar(),
            content=ft.Row(tight=True,spacing=8,controls=[ft.Icon(ft.Icons.MENU,color=WHITE),self.nav_title]))
        nav=[]
        labels=dict((key,label) for label,key in SECTIONS)
        def entry(key,label=None):
            item=ft.Container(padding=ft.padding.symmetric(10,12),border_radius=8,
                on_click=lambda e,k=key:self.navigate(k),
                content=ft.Row(spacing=10,controls=[ft.Icon(self._section_icon(key),size=18,color=WHITE),
                                                   ft.Text(label or labels[key],color=WHITE,size=13)]))
            self.nav_items[key]=item
            return item
        nav.append(entry('dashboard','Resumen'))
        for title,keys in [('Pedidos',['replenishments','notes','packages']),('Ventas',['sales','refunds'])]:
            nav.append(ft.Container(padding=ft.padding.only(left=12,top=16,bottom=5),
                       content=ft.Text(title,color='#AFC8FF',size=12,weight=ft.FontWeight.BOLD)))
            nav.extend(entry(key,'Venta' if key=='sales' else None) for key in keys)
        nav.append(ft.Divider(color='#314561'))
        nav.extend(entry(key) for key in ['locations','categories','suppliers','products','stock','reports'])
        self.sidebar=ft.Container(width=0,visible=False,bgcolor=SIDEBAR,padding=10,
            content=ft.Column(scroll=ft.ScrollMode.AUTO,expand=True,spacing=3,controls=[
                ft.Row(alignment=ft.MainAxisAlignment.SPACE_BETWEEN,controls=[
                    ft.Text('Secciones',color=WHITE,weight=ft.FontWeight.BOLD),
                    ft.IconButton(icon=ft.Icons.CLOSE,icon_color=WHITE,tooltip='Cerrar menú',
                                  on_click=lambda e:self._toggle_sidebar())]),*nav]))
        self.mobile_bar=ft.Container(width=float('inf'),bgcolor=SIDEBAR,padding=8,
            content=ft.Row(controls=[self.navigation_menu]))
        self.root=ft.Column(expand=True,spacing=0,horizontal_alignment=ft.CrossAxisAlignment.STRETCH,
                            controls=[self.mobile_bar,ft.Row(expand=True,spacing=0,
                                       vertical_alignment=ft.CrossAxisAlignment.START,
                                       controls=[self.sidebar,self.main_content])])

    def _toggle_sidebar(self):
        self.sidebar_open=not self.sidebar_open
        self._apply_responsive_layout()
        self.page.update()

    def _on_resized(self, event):
        width=getattr(event,'width',None)
        self._viewport_width=width if isinstance(width,(int,float)) and width>0 else getattr(self.page,'width',None)
        self._apply_responsive_layout()
        self.page.update()

    def _apply_responsive_layout(self):
        width = getattr(self,'_viewport_width',None) or getattr(self.page, "width", None)
        if not width:
            width=getattr(getattr(self.page,'window',None),'width',None) or 1000
        self.sidebar.visible=self.sidebar_open
        self.sidebar.width=min(248,width*0.58) if self.sidebar_open else 0
        content_width=max(120,width-self.sidebar.width)
        compact = content_width < 850
        self.mobile_bar.visible = True
        self.header.padding = ft.padding.symmetric(12, 14) if compact else ft.padding.symmetric(17, 28)
        self.feedback_bar.margin = ft.margin.symmetric(horizontal=12 if compact else 24)
        self.section_wrapper.padding = ft.padding.symmetric(3, 12 if compact else 24)
        # Se calcula el ancho de cada contenedor, no solo el máximo de cada campo.
        for control in self.main_content.controls:
            self._fit_form_fields(control,content_width)

    def _fit_form_fields(self, control, maximum_width):
        def inset(value):
            if isinstance(value,(float,int)): return value*2
            return (getattr(value,'left',0) or 0)+(getattr(value,'right',0) or 0)
        if isinstance(control,ft.Container):
            maximum_width=max(80,maximum_width-inset(control.margin))
            if isinstance(control.width,(int,float)) and control.width!=float('inf'):
                preferred=getattr(control,'_preferred_width',control.width)
                control._preferred_width=preferred
                control.width=min(preferred,maximum_width)
                maximum_width=control.width
            maximum_width=max(80,maximum_width-inset(control.padding))
        if hasattr(control,'_table_views'):
            control._refresh_layout=lambda:self._fit_form_fields(control,maximum_width)
            desktop,mobile=control._table_views
            threshold=getattr(control,'_desktop_min_width',650)
            desktop.visible=maximum_width>=threshold
            mobile.visible=maximum_width<threshold
            if hasattr(control,'_grid'):
                control._grid.width=max(maximum_width,110*len(control._grid.columns))
        if isinstance(control,(ft.TextField,ft.Dropdown,ft.ElevatedButton,ft.OutlinedButton)):
            preferred=getattr(control,'_preferred_width',control.width)
            control._preferred_width=preferred
            if maximum_width<600:
                control.width=maximum_width
            else:
                control.width=min(preferred,maximum_width) if isinstance(preferred,(int,float)) else None
        if isinstance(control,(ft.LineChart,ft.BarChart)):
            control.width=maximum_width
        if isinstance(control,ft.Row):
            if hasattr(control,'_dashboard_columns'):
                count=min(control._dashboard_columns,max(1,int((maximum_width+12)/270)))
                width=(maximum_width-12*(count-1))/count
                control.wrap=True
                for child in control.controls:
                    child.width=width
                    child._preferred_width=width
                    self._fit_form_fields(child,width)
                return
            if getattr(control,'_replenishment_split',False) or getattr(control,'_package_overview',False):
                package_overview=getattr(control,'_package_overview',False)
                stacked=not package_overview and maximum_width<1180
                control.wrap=stacked
                control.run_spacing=16
                if package_overview:
                    control.scroll=ft.ScrollMode.AUTO
                    available=max(800,maximum_width-16)
                    widths=[available*0.38,available*0.62]
                else:
                    widths=[maximum_width,maximum_width] if stacked else [(maximum_width-16)*0.54,(maximum_width-16)*0.46]
                for child,width in zip(control.controls,widths):
                    child.width=width
                    child._preferred_width=width
                    self._fit_form_fields(child,width)
                return
            if hasattr(control,'_date_field'):
                control.width=maximum_width if maximum_width<600 else min(234,maximum_width)
                control.wrap=False
                control._date_field.width=max(80,control.width-44)
                return
            if control.scroll is not None:
                return  # El ancho de la tabla de escritorio se desplaza dentro de su contenedor.
            control.wrap=True
            control.run_spacing=10
        for child in (getattr(control,"controls",None) or []):
            self._fit_form_fields(child,maximum_width)
        content = getattr(control, "content", None)
        if content is not None:
            self._fit_form_fields(content, maximum_width)

    def _update_navigation(self):
        label=next(label for label,key in SECTIONS if key==self.section)
        self.nav_title.value=f'Menú · {label}'
        for key,item in self.nav_items.items():
            active=key==self.section
            item.bgcolor='#29436B' if active else SIDEBAR
            item.border=ft.border.only(left=ft.BorderSide(3,'#AFC8FF')) if active else None
            item.content.controls[1].weight=ft.FontWeight.BOLD if active else ft.FontWeight.NORMAL

    @staticmethod
    def _section_icon(key):
        return {
            "dashboard": ft.Icons.GRID_VIEW_ROUNDED, "locations": ft.Icons.STORE_OUTLINED,
            "categories": ft.Icons.CATEGORY_OUTLINED, "suppliers": ft.Icons.LOCAL_SHIPPING_OUTLINED,
            "products": ft.Icons.INVENTORY_2_OUTLINED, "stock": ft.Icons.WAREHOUSE_OUTLINED,
            "replenishments": ft.Icons.ADD_BOX_OUTLINED, "notes": ft.Icons.RECEIPT_LONG_OUTLINED,
            "packages": ft.Icons.ALL_INBOX_OUTLINED, "sales": ft.Icons.POINT_OF_SALE_OUTLINED,
            "refunds": ft.Icons.REPLAY_OUTLINED, "reports": ft.Icons.INSERT_CHART_OUTLINED,
        }.get(key, ft.Icons.CIRCLE_OUTLINED)

    def _section_subtitle(self):
        return {
            "dashboard": "Vista general de la operación",
            "locations": "Administrá centros de distribución y locales",
            "categories": "Organizá el catálogo de productos",
            "suppliers": "Gestioná los proveedores del negocio",
            "products": "Administrá productos, precios y mínimos",
            "stock": "Consultá disponibilidad y unidades pendientes",
            "replenishments": "Prepará pedidos de reposición desde el CD",
            "notes": "Seguimiento de remitos y entregas",
            "packages": "Controlá bultos, precintos y recepción",
            "sales": "Registrá ventas y medios de pago",
            "refunds": "Gestioná devoluciones de ventas",
            "reports": "Consultá y exportá información del negocio",
        }.get(self.section, "Sistema local · datos actuales")

    def _summary(self, levels, packages):
        metrics = (
            ("Disponibles", sum(r["available_quantity"] for r in levels), "Listas para vender"),
            ("Pendientes", sum(r["pending_quantity"] for r in levels), "Aguardan verificación"),
            ("Alertas de mínimo", sum(bool(r["at_minimum"]) for r in levels), "Producto por local"),
            ("Bultos por verificar", sum(r["status"] == "Recibido" for r in packages), "Recibidos"),
        )
        return [ft.Container(padding=ft.padding.symmetric(0, 20), content=ft.Row(wrap=True, spacing=10,
                 controls=[ft.Container(width=205, bgcolor=WHITE, border=ft.border.all(1, LINE),
                                        border_radius=12, padding=12,
                                        content=ft.Column(spacing=1, controls=[ft.Text(label.upper(), size=10, color=MUTED),
                                               ft.Text(str(value), size=23, weight=ft.FontWeight.BOLD, color=ORANGE),
                                               ft.Text(detail, size=10, color=MUTED)])) for label, value, detail in metrics]))]

    def _section_controls(self):
        builders = {
            "dashboard": self._dashboard, "locations": self._locations, "categories": self._categories,
            "suppliers": self._suppliers, "products": self._products, "stock": self._stock,
            "replenishments": self._replenishments, "notes": self._notes, "packages": self._packages,
            "sales": self._sales, "refunds": self._refunds, "reports": self._reports,
        }
        self.section_wrapper = ft.Container(width=float("inf"), padding=ft.padding.symmetric(3, 24), content=builders[self.section]())
        return [self.section_wrapper]

    def _pick_edit(self, row):
        self._capture_product_draft()
        self.edit_id = row["id"]
        if self.section in self.catalog_form_open:
            self.catalog_form_open[self.section] = True
        self.render()

    def _new_catalog_item(self):
        self._clear_edit()
        self.catalog_form_open[self.section] = True
        self.render()

    def _dashboard(self):
        from .dashboard_view import DashboardView
        if self.dashboard_view is None:
            self.dashboard_view=DashboardView(self)
        return self.dashboard_view.build()

    @staticmethod
    def _metric_card(label, value, detail):
        return ft.Container(width=230, bgcolor=WHITE, border=ft.border.all(1, LINE), border_radius=13, padding=17,
            content=ft.Column(spacing=5, controls=[
                ft.Row(alignment=ft.MainAxisAlignment.SPACE_BETWEEN, controls=[
                    ft.Text(label, size=12, color=MUTED, weight=ft.FontWeight.W_500),
                    ft.Container(width=30, height=30, border_radius=9, bgcolor=PALE, alignment=ft.alignment.center,
                                 content=ft.Icon(ft.Icons.ANALYTICS_OUTLINED, size=16, color=ORANGE)),
                ]),
                ft.Text(str(value), size=25, weight=ft.FontWeight.BOLD, color=INK),
                ft.Text(detail, size=11, color=MUTED),
            ]))

    def _open_stock(self, row):
        self.report_filter["stock_loc"] = str(row["location_id"])
        self.report_filter["stock_product"] = str(row["product_id"])
        self.navigate("stock")

    def _open_package(self, row):
        self.navigate("packages",package_id=row['id'])

    def _open_sale(self, row):
        self.navigate("sales",sale_id=row['id'])

    def _catalog_table(self, rows, fields):
        return data_table(fields, rows, self._pick_edit)

    def _state_filter(self, section):
        field=choices("Mostrar",[{"id":"1","name":"Activos"},{"id":"0","name":"Inactivos"}],self.list_filters.get(section,"1"),160)
        def change(event):
            self.list_filters[section]=field.value
            self.render()
        field.on_change=change
        return field

    def _search(self, section, label):
        field=text_input(label,self.search_terms.get(section,""),290)
        def change(event):
            self.search_terms[section]=field.value
            updater=getattr(self,"_live_search_update",None)
            if updater: updater()
        field.on_change=change
        return field

    def _locations(self):
        rows = self.context["locations"]
        current = next((r for r in rows if r["id"] == self.edit_id), None)
        name = text_input("Nombre", current["name"] if current else "")
        kind = choices("Tipo", [{"id": "CD", "name": "Centro de Distribución"},
                               {"id": "LOCAL", "name": "Local"}], current["location_type"] if current else "LOCAL")
        desc = text_input("Descripción", current["description"] if current else "", 260)
        active = choices("Activo", [{"id": "1", "name": "Sí"}, {"id": "0", "name": "No"}], current["active"] if current else "1", 110)
        def save():
            if current: return self.inventory.update_location(current["id"], name.value, desc.value, active.value == "1")
            return self.inventory.create_location(name.value, kind.value, desc.value, active.value == "1")
        form=panel("Local o centro de distribución", ft.Row(wrap=True, controls=[name, kind, desc, active]),
                         ft.Row(controls=[button("Guardar", lambda e: self.execute(save), True),
                                          button("Nuevo", lambda e: self._clear_edit())]))
        listing=panel("Ubicaciones",button("Nuevo local o CD",lambda e:self._new_catalog_item(),True),self._state_filter("locations"),self._catalog_table(
                             [r for r in rows if str(r["active"])==self.list_filters.get("locations","1")], [("id","ID"),("name","Nombre"),
                               ("location_type","Tipo"),("description","Descripción"),("active","Activo")]))
        return ft.Column(controls=([form] if self.catalog_form_open["locations"] else [])+[listing])

    def _clear_edit(self):
        if self.section == "products":
            self.product_drafts.clear()
            self.product_form_fields = None
        self.edit_id = None
        self.render()

    def _categories(self):
        rows = self.inventory.categories()
        current = next((r for r in rows if r["id"] == self.edit_id), None)
        name = text_input("Categoría", current["name"] if current else "", 300)
        def save():
            return (self.inventory.update_category(current["id"], name.value) if current
                    else self.inventory.create_category(name.value))
        return ft.Column(controls=[panel("Categoría", ft.Row(controls=[name, button("Guardar", lambda e: self.execute(save), True),
                                                            button("Nueva", lambda e: self._clear_edit())])),
                                   panel("Categorías", self._catalog_table(rows, [("id","ID"),("name","Nombre")]))])

    def _suppliers(self):
        rows = self.inventory.suppliers()
        current = next((r for r in rows if r["id"] == self.edit_id), None)
        tax = text_input("CUIT", current["tax_id"] if current else "")
        name = text_input("Razón social", current["name"] if current else "")
        contact = text_input("Contacto", current["contact"] if current else "", 260)
        active = choices("Activo", [{"id":"1","name":"Sí"},{"id":"0","name":"No"}], current["active"] if current else "1", 110)
        def save():
            if current: return self.inventory.update_supplier(current["id"],tax.value,name.value,contact.value,active.value=="1")
            return self.inventory.create_supplier(tax.value,name.value,contact.value,active.value=="1")
        listing=panel("Proveedores",ft.Row(wrap=True,controls=[button("Nuevo proveedor",lambda e:self._new_catalog_item(),True),self._search("suppliers","Buscar CUIT o razón social"),self._state_filter("suppliers")]),
            ft.Container(width=float('inf')))
        holder=listing.content.controls[-1]
        def refresh_list():
            term=self.search_terms['suppliers'].casefold()
            digits=''.join(c for c in term if c.isdigit())
            found=[r for r in rows if str(r['active'])==self.list_filters.get('suppliers','1') and
                   (term in r['name'].casefold() or bool(digits) and digits in r['tax_id'])]
            holder.content=self._catalog_table(found,[("id","ID"),("tax_id","CUIT"),("name","Razón social"),
                ("contact","Contacto"),("active","Activo")])
            self._apply_responsive_layout()
            self.page.update()
        self._live_search_update=refresh_list
        refresh_list()
        form=panel("Proveedor", ft.Row(wrap=True, controls=[tax,name,contact,active]),
                   ft.Row(controls=[button("Guardar",lambda e:self.execute(save),True),button("Nuevo",lambda e:self._clear_edit())]))
        return ft.Column(controls=([form] if self.catalog_form_open["suppliers"] else [])+[listing])

    def _products(self):
        rows = self.context["products"]
        current = next((r for r in rows if r["id"] == self.edit_id), None)
        draft = self.product_drafts.get(self.edit_id, {})
        def initial(key, value=""):
            return draft.get(key, value)
        code=text_input("Código / SKU",initial("code",current["code"] if current else ""))
        name=text_input("Producto",initial("name",current["name"] if current else ""))
        category=choices("Categoría",self.inventory.categories(),initial("category",current["category_id"] if current else None))
        price=money_input("Precio ($)",current["price_cents"] if current else None,170,draft.get("price"))
        cost=money_input("Costo de referencia ($)",current["reference_cost_cents"] if current else None,210,draft.get("cost"))
        minimum=number_input("Mínimo",initial("minimum",current["minimum_stock"] if current else ""),110)
        suppliers_by_id={r["id"]:r["tax_id"] for r in self.inventory.suppliers()}
        supplier_cuits=",".join(suppliers_by_id[i] for i in self.inventory.product_supplier_ids(current["id"])) if current else ""
        suppliers=text_input("CUIT de proveedores, separados por coma",initial("suppliers",supplier_cuits),310)
        active=choices("Activo",[{"id":"1","name":"Sí"},{"id":"0","name":"No"}],initial("active",current["active"] if current else "1"),110)
        self.product_form_target = self.edit_id
        self.product_form_fields = {"code":code,"name":name,"category":category,"price":price,
                                    "cost":cost,"minimum":minimum,"suppliers":suppliers,"active":active}
        for key, control in self.product_form_fields.items():
            previous = control.on_change
            def remember(event, field=key, target=self.edit_id, previous_handler=previous):
                if previous_handler:
                    previous_handler(event)
                self.product_drafts.setdefault(target, {})[field] = event.control.value
            control.on_change = remember
        def save():
            ids=self.inventory.resolve_supplier_cuits([part.strip() for part in (suppliers.value or "").split(",") if part.strip()])
            args=(code.value,name.value,selected(category,"categoría"),money_to_cents(price.value,"Precio"),
                  money_to_cents(cost.value,"Costo"),required_int(minimum.value,"Mínimo"))
            if current:
                result=self.inventory.update_product(current["id"],*args,active=active.value=="1",supplier_ids=ids)
            else:
                result=self.inventory.create_product(*args,supplier_ids=ids,active=active.value=="1")
            self.product_drafts.pop(self.edit_id, None)
            self.product_form_fields = None
            return result
        listing=panel("Productos",ft.Row(wrap=True,controls=[button("Nuevo producto",lambda e:self._new_catalog_item(),True),self._search("products","Buscar nombre o código"),self._state_filter("products")]),ft.Container(width=float('inf')))
        holder=listing.content.controls[-1]
        def refresh_list():
            term=self.search_terms['products'].casefold()
            found=[r for r in rows if str(r['active'])==self.list_filters.get('products','1') and
                   (term in r['name'].casefold() or term in r['code'].casefold())]
            holder.content=data_table([("id","ID"),("code","Código"),("name","Producto"),
                ("category_name","Categoría"),("price_cents","Precio"),
                ("reference_cost_cents","Costo"),("minimum_stock","Mínimo"),("active","Activo")],
                found,self._pick_edit,money_columns=("price_cents","reference_cost_cents"))
            self._apply_responsive_layout()
            self.page.update()
        self._live_search_update=refresh_list
        refresh_list()
        form=panel("Datos del producto", ft.Text("Completá los datos de catálogo y abastecimiento.",size=12,color=MUTED),
                         ft.Row(wrap=True,spacing=12,run_spacing=8,controls=[code,name,category,price]),
                         ft.Row(wrap=True,spacing=12,run_spacing=8,controls=[cost,minimum,suppliers,active]),
                         ft.Row(controls=[button("Guardar",lambda e:self.execute(save),True),button("Nuevo",lambda e:self._clear_edit())]))
        return ft.Column(controls=([form] if self.catalog_form_open["products"] else [])+[listing])

    def _stock(self):
        loc=choices("Local",self.context["locals"],self.report_filter.get("stock_loc"),all_option=True)
        product=choices("Producto",[p for p in self.context["products"] if p["active"]],self.report_filter.get("stock_product"),all_option=True)
        def apply():
            self.report_filter["stock_loc"]=optional_choice_value(loc)
            self.report_filter["stock_product"]=optional_choice_value(product)
            self.render()
        loc_value=optional_choice_value(loc)
        product_value=optional_choice_value(product)
        rows=[{**r,"alert":"Bajo mínimo" if r["at_minimum"] else "En nivel"} for r in self.context["levels"]
              if (not loc_value or str(r["location_id"])==loc_value) and
                 (not product_value or str(r["product_id"])==product_value)]
        return ft.Column(controls=[panel("Filtros de existencias",ft.Row(wrap=True,controls=[loc,product,button("Consultar",lambda e:apply(),True)])),
                          panel("Disponible significa stock verificado; pendiente aún no se vende",
                                data_table([("location","Local"),("code","Código"),("product","Producto"),
                                            ("available_quantity","Disponible"),("pending_quantity","Pendiente"),
                                            ("minimum_stock","Mínimo"),("alert","Alerta")],rows,state_columns=("alert",)))])

    def _replenishments(self):
        local=choices("Destino local",self.context["locals"],self.order_destination)
        product=choices("Producto",[r for r in self.context["products"] if r["active"]])
        quantity=number_input("Cantidad","",130)
        def add():
            destination = selected(local,"local")
            pid=selected(product,"producto")
            amount=required_int(quantity.value,"Cantidad",True)
            if self.order_lines and self.order_destination!=destination:
                raise ValueError('Completá el pedido actual antes de cambiar de local')
            self.order_destination=destination
            existing=next((q for p,q in self.order_lines if p==pid),0)
            self.order_lines=[(p,q) for p,q in self.order_lines if p!=pid]+[(pid,existing+amount)]
        def create():
            if not self.order_lines: raise ValueError("Agregá al menos un producto")
            if self.suggested_stock_token is not None and selected(local,"local") != self.order_destination:
                raise ValueError("La sugerencia corresponde a otro local. Vaciá el pedido antes de cambiar el destino.")
            result=self.inventory.create_replenishment(selected(local,"local"),self.order_lines,
                expected_stock=self.suggested_stock_token)
            self.order_lines=[]
            self.suggested_stock_token=None
            self.selected_replenishment=None
            self.preferred_order_id=result
            return result
        names={r["id"]:r["name"] for r in self.context["products"]}
        lines=[{"product_id":pid,"product":names.get(pid,str(pid)),"quantity":qty} for pid,qty in self.order_lines]
        orders=self.inventory.replenishments()
        selected_order=next((row for row in orders if row["id"]==self.selected_replenishment),None)
        controls=[panel("Nueva reposición desde el CD",ft.Text(
                            "Sugerencia precargada: revisá las cantidades. Podés quitar y volver a agregar un producto con otra cantidad. Si cambió el stock, volvé a cargar la sugerencia desde Resumen." if self.suggested_stock_token is not None else
                            "1. Elegí destino, producto y cantidad. 2. Agregá el producto. 3. Creá la orden.",size=12,color=MUTED),
                        ft.Row(wrap=True,controls=[local,product,quantity,
                            button("Agregar producto",lambda e:self.execute(add,"Producto agregado al pedido")),
                            button("Crear reposición",lambda e:self.execute(create,
                                "Reposición creada. Siguiente paso: prepará el remito en Remitos"),True)]),
                        ft.Text(f"Productos cargados: {len(lines)}",weight=ft.FontWeight.BOLD,color=INK),
                        data_table([("product","Producto"),("quantity","Cantidad")],lines,
                                   lambda row:self._remove_order_line(row["product_id"]),action_label="Quitar"))]
        orders_table=data_table([("id","ID"),("destination","Destino"),
                                ("status","Estado"),("created_at","Fecha")],orders,
                               self._pick_replenishment,state_columns=("status",),
                               selected_id=self.selected_replenishment)
        orders_table._desktop_min_width=560
        orders_panel=panel("Órdenes de reposición",orders_table)
        if selected_order:
            detail_table=data_table([("code","Código"),("name","Producto"),
                                     ("requested_quantity","Solicitado")],
                                    self.inventory.replenishment_lines(selected_order["id"]))
            detail_table._desktop_min_width=420
            detail_panel=panel(f"Detalle de orden #{selected_order['id']}",
                ft.Text(selected_order['destination'],size=14,color=ORANGE,weight=ft.FontWeight.BOLD),
                detail_table,
                button("Continuar: crear remito",lambda e:self._open_note_for_order(selected_order["id"]),True))
            detail_panel.border=ft.border.all(2,ORANGE)
        else:
            detail_panel=panel("Detalle de la reposición",
                ft.Text("Seleccioná una orden de la lista para ver sus productos.",color=MUTED))
        split=ft.Row(spacing=16,vertical_alignment=ft.CrossAxisAlignment.START,
                     controls=[orders_panel,detail_panel])
        split._replenishment_split=True
        controls.append(split)
        return ft.Column(controls=controls)

    def _remove_order_line(self, product_id):
        self.order_lines=[line for line in self.order_lines if line[0]!=product_id]
        if not self.order_lines:
            self.suggested_stock_token=None
        self.render()

    def _pick_replenishment(self, row):
        self.selected_replenishment=row["id"]
        self.render()

    def _open_note_for_order(self, order_id):
        self.preferred_order_id=order_id
        self.navigate("notes")

    def _notes(self):
        orders=self.inventory.replenishments()
        order_options=[{"id":r["id"],"name":f"#{r['id']} · {r['destination']}"}
                       for r in orders if r["status"] not in ("CERRADA","CANCELADA")]
        order=choices("Reposición",order_options,self.preferred_order_id)
        number=text_input("Número de remito")
        notes=self.inventory.delivery_notes()
        current=next((r for r in notes if r["id"]==self.selected_note),None)
        return ft.Column(controls=[panel("Preparar remito",ft.Row(wrap=True,controls=[order,number,
                button("Crear remito",lambda e:self.execute(lambda:self.inventory.create_delivery_note(
                    selected(order,"reposición"),number.value),"Remito creado"),True,
                    disabled=not order_options)])),
                panel("Remitos y control documental",data_table([("id","ID"),("number","Remito"),
                    ("replenishment_id","Reposición"),("status","Estado"),
                    ("document_status","Control"),("destination_name","Local destino")],notes,
                    self._pick_note,state_columns=("status","document_status"),can_pick=lambda r:self._note_can_receive_more(r)),
                    ft.Text(f"Remito seleccionado: {current['number']}" if current else "Seleccioná un remito para continuar."),
                    ft.Text("Seleccionar permite continuar un remito con cantidades pendientes. Verificar un bulto habilita automáticamente su contenido en el stock del local."))])

    def _note_can_receive_more(self, note):
        if note["document_status"] == "Rechazado":
            return False
        return any(row["requested_quantity"] > row["allocated_quantity"]
                   for row in self.inventory.replenishment_lines(note["replenishment_id"]))

    def _pick_note(self,row):
        self.selected_note=row["id"]
        packages=self.context["packages"]
        if self._note_can_receive_more(row):
            self.selected_package=None
            self.selected_package_line=None
            self.navigate("packages")
        else:
            self.render()

    def _packages(self):
        notes=self.inventory.delivery_notes()
        open_notes=[r for r in notes if self._note_can_receive_more(r)]
        note=choices("Remito",[{"id":r["id"],"name":r["number"]} for r in open_notes],self.selected_note)
        if not open_notes:
            note.hint_text="No hay remitos disponibles"
            note.width=310
            note.disabled=True
        note.on_change=lambda e:setattr(self,"selected_note",selected(note,"remito"))
        identifier=text_input("Identificador del bulto")
        packages=self.context["packages"]
        current=next((r for r in packages if r["id"]==self.selected_package),None)
        show_detail=self.package_view=="detail" and current is not None
        if not show_detail:
            self.package_view="list"
            return ft.Column(controls=[panel("Nuevo bulto",ft.Row(wrap=True,controls=[note,identifier,
                    button("Crear bulto",lambda e:self.execute(lambda:self.inventory.create_package(
                        selected(note,"remito"),identifier.value),"Bulto creado"),True,
                        disabled=not open_notes)])),
                  panel("Bultos y control por precinto",ft.Text("Preparado → Precintado → En tránsito → Recibido → Verificado / Rechazado",size=12,color=MUTED),
                        data_table([("id","ID"),("identifier","Bulto"),("delivery_note","Remito"),
                                    ("status","Estado"),("seal_code","Precinto"),("seal_check","Control")],
                                   packages,self._pick_package,state_columns=("status","seal_check"),
                                   selected_id=self.selected_package))])
        controls=[ft.Row(controls=[ft.TextButton("Volver a bultos",icon=ft.Icons.ARROW_BACK,
                                               on_click=lambda e:self._back_to_packages())]),
                  ft.Container(bgcolor=PALE,border=ft.border.all(1,ORANGE),border_radius=10,padding=14,
                      content=ft.Row(wrap=True,spacing=16,controls=[
                          ft.Text(f"Bulto seleccionado: {current['identifier']}",weight=ft.FontWeight.BOLD,color=ORANGE),
                          ft.Text(f"Remito: {current['delivery_note']}",color=INK),
                          state_cell(current['status'])]))]
        if current:
            note_row=next(r for r in notes if r["id"]==current["delivery_note_id"])
            lines=self.inventory.replenishment_lines(note_row["replenishment_id"])
            line=choices("Línea de reposición",[
                {"id":r["id"],"name":f"{r['code']} · embalado {r['allocated_quantity']} / solicitado {r['requested_quantity']} · restan {r['requested_quantity']-r['allocated_quantity']}"}
                for r in lines],self.selected_package_line,width=480)
            qty=number_input("Cantidad","",130)
            seal=text_input("Código de precinto")
            status=current["status"]
            def add_content():
                line_id=selected(line,"línea")
                self.selected_package_line=line_id
                amount=required_int(qty.value,"Cantidad",True)
                selected_line=next(row for row in lines if row["id"]==line_id)
                remaining=selected_line["requested_quantity"]-selected_line["allocated_quantity"]
                if amount>remaining:
                    raise ValueError(f"Solo quedan {remaining} unidades por embalar de {selected_line['code']}")
                return self.inventory.add_package_line(current["id"],line_id,amount)
            contents=self.inventory.package_lines(current["id"])
            history=self.inventory.package_history(current["id"])
            content_table=data_table([("name","Producto"),("quantity","Cantidad")],contents)
            content_table._desktop_min_width=260
            history_table=data_table([("status","Estado"),("occurred_at","Fecha"),
                                      ("actor","Responsable"),("note","Nota")],
                                     history,state_columns=("status",))
            history_table._desktop_min_width=440
            overview=ft.Row(spacing=16,vertical_alignment=ft.CrossAxisAlignment.START,controls=[
                panel("Contenido del bulto",
                      ft.Text(f"{len(contents)} productos · {sum(r['quantity'] for r in contents)} unidades",size=12,color=MUTED),
                      content_table),
                panel("Historial del bulto",history_table),
            ])
            overview._package_overview=True
            controls.append(panel("Operaciones del bulto",
                ft.Row(wrap=True,controls=[line,qty,button("Agregar contenido",lambda e:self.execute(
                    add_content,"Contenido agregado"),
                    disabled=status!="Preparado")]),
                ft.Row(wrap=True,controls=[seal,
                    button("Precintar",lambda e:self.execute(lambda:self._seal_package(current["id"],seal.value)),disabled=status!="Preparado"),
                    button("Despachar",lambda e:self.execute(lambda:self.inventory.dispatch_package(current["id"])),
                           disabled=status!="Precintado" or any(p["delivery_note_id"]==current["delivery_note_id"]
                               and p["status"]=="Preparado" for p in packages)),
                    button("Recibir intacto",lambda e:self.execute(lambda:self.inventory.receive_package(current["id"],True)),disabled=status!="En tránsito"),
                    button("Recibir violado / rechazar",lambda e:self._confirm_reject(current["id"]),disabled=status!="En tránsito"),
                    button("Verificar",lambda e:self.execute(lambda:self.inventory.verify_package(current["id"]),
                           "Bulto verificado: productos disponibles en el stock del local"),
                           primary=True,disabled=current["seal_check"]!="INTACTO" or
                           (status!="Recibido" and not self.inventory.package_requires_release(current["id"])))])))
            controls.append(overview)
        return ft.Column(controls=controls)

    def _pick_package(self,row):
        if not any(p["id"]==row["id"] for p in self.context["packages"]):
            return
        self.selected_package=row["id"]
        self.selected_package_line=None
        self.package_view="detail"
        self.feedback=None
        self.render()
        if self.main_content.page is not None:
            self.main_content.scroll_to(offset=0,duration=0)

    def _back_to_packages(self):
        self.package_view="list"
        self.selected_package_line=None
        self.feedback=None
        self.render()
        if self.main_content.page is not None:
            self.main_content.scroll_to(offset=0,duration=0)

    def _seal_package(self, package_id, seal):
        if not self.inventory.package_lines(package_id): raise ValueError("Agregá contenido antes de precintar")
        return self.inventory.seal_package(package_id,seal)

    def _confirm_reject(self, package_id):
        dialog=ft.AlertDialog(modal=True,title=ft.Text("Confirmar precinto violado"),
            content=ft.Text("El bulto quedará rechazado y sus unidades no estarán disponibles para vender."),
            actions=[ft.TextButton("Cancelar",on_click=lambda e:self._close_dialog()),
                     button("Confirmar rechazo",lambda e:self._reject(package_id),True)])
        self.current_dialog = dialog
        self.page.open(dialog)

    def _reject(self,package_id):
        self._close_dialog()
        self.execute(lambda:self.inventory.receive_package(package_id,False),"Bulto rechazado")

    def _sales(self):
        local=choices("Local",self.context["locals"],self.sale_location)
        local_id=int(local.value) if local.value else None
        balances=self.inventory.stock(location_id=local_id) if local_id else []
        available={row["product_id"]:row["available_quantity"] for row in balances}
        sellable=[{"id":row["id"],
                   "name":f"{row['name']} · {available[row['id']]} disponibles · {format_cents(row['price_cents'])}"}
                  for row in self.context["products"] if row["active"] and available.get(row["id"],0)>0]
        product=choices("Producto con stock verificado",sellable,width=370)
        def change_local(e):
            new_location=selected(local,"local")
            if self.cart and self.cart_location!=new_location:
                local.value=str(self.cart_location)
                self.page.update()
                self.notice("Local del carrito", "Terminá o vaciá el carrito antes de cambiar de local.", True)
                return
            self.sale_location=new_location
            self.render()
        local.on_change=change_local
        qty=number_input("Cantidad","",120)
        def add_line():
            pid=selected(product,"producto"); location=selected(local,"local")
            if self.cart and self.cart_location != location:
                raise ValueError("El carrito pertenece a otro local; completá esa venta antes de cambiar")
            self.sale_location=location
            quantity=required_int(qty.value,"Cantidad",True)
            previous=sum(r.quantity for r in self.cart if r.product_id==pid)
            available=sum(r["available_quantity"] for r in self.inventory.stock(pid,location))
            if quantity+previous>available: raise ValueError(f"Stock disponible: {available}")
            self.cart=[r for r in self.cart if r.product_id!=pid]+[SaleLineInput(pid,quantity+previous)]
            self.cart_location=location
        method=choices("Medio de pago",[{"id":m,"name":PAYMENT_METHOD_LABELS[m]} for m in sorted(VALID_METHODS-{'OTRO'})],self.payment_method,width=190)
        amount=money_input("Importe ($)",width=170)
        amount.visible=method.value=='EFECTIVO'
        def change_method(e):
            self.payment_method=method.value
            amount.visible=method.value=='EFECTIVO'
            self.page.update()
        method.on_change=change_method
        def add_payment():
            value=money_to_cents(amount.value,"Pago",True) if method.value=='EFECTIVO' else max(0,total-sum(p.amount_cents for p in self.payments))
            if value<=0: raise ValueError('La venta ya está cubierta por los pagos cargados')
            self.payments.append(PaymentInput(method.value,value))
        products={r["id"]:r for r in self.context["products"]}
        cart_rows=[{"product_id":x.product_id,"product":products[x.product_id]["name"],"quantity":x.quantity,
                    "price":products[x.product_id]["price_cents"],
                    "subtotal":x.quantity*products[x.product_id]["price_cents"]} for x in self.cart]
        payment_rows=[{"index":index,"method":p.method,"amount":p.amount_cents,"reference":p.reference}
                      for index,p in enumerate(self.payments)]
        total=sum(row["subtotal"] for row in cart_rows)
        paid=sum(row["amount"] for row in payment_rows)
        remaining=total-paid
        sales=self.sales.sales()
        screens=[
            panel("Nueva venta",ft.Text("Se muestran solo productos con stock disponible y verificado en el local elegido.",size=12,color=MUTED),
                ft.Row(wrap=True,controls=[local,product,qty,
                button("Agregar producto",lambda e:self.execute(add_line,"Producto agregado"))]),
                data_table([("product","Producto"),("quantity","Cantidad"),("price","Precio"),("subtotal","Subtotal")],
                           cart_rows,lambda row:self._remove_sale_line(row["product_id"]),action_label="Quitar",
                           money_columns=("price","subtotal")),
                ft.Text(f"Total de la venta: {format_cents(total)}",
                        weight=ft.FontWeight.BOLD,color=INK)),
            panel("Cobros",ft.Row(wrap=True,controls=[method,amount,
                button("Agregar pago",lambda e:self.execute(add_payment,"Pago agregado"))]),
                ft.Text("Efectivo: ingresá lo recibido. Los pagos electrónicos cubren el saldo pendiente.",size=12,color=MUTED),
                data_table([("method","Medio"),("amount","Importe recibido")],
                           payment_rows,lambda row:self._remove_payment(row["index"]),action_label="Quitar",
                           money_columns=("amount",)),
                ft.Text(f"Total: {format_cents(total)} · Recibido: {format_cents(paid)} · " +
                        (f"Vuelto a entregar: {format_cents(-remaining)}" if remaining<0 else f"Falta cobrar: {format_cents(remaining)}"),
                        weight=ft.FontWeight.BOLD,color=GREEN if self.cart and remaining<=0 else RED),
                button("Registrar venta y emitir comprobante",lambda e:self.execute(
                    lambda:self._register_sale(selected(local,"local")),"Venta y comprobante creados"),True)),
            panel("Ventas y comprobantes",data_table([("id","ID"),("receipt_number","Comprobante"),
                    ("location","Local"),("total_cents","Total"),("occurred_at","Fecha")],sales,self._pick_sale,
                    money_columns=("total_cents",))),
            *([panel("Detalles de la venta seleccionada",data_table([("id","ID"),("name","Producto"),
                    ("quantity","Cantidad"),("unit_price_cents","Precio"),("unit_cost_cents","Costo")],
                    self.sales.sale_lines(self.selected_sale),money_columns=("unit_price_cents","unit_cost_cents")))] if self.selected_sale else [])]
        visible=screens[:1] if self.sale_view=='cart' else screens[1:2] if self.sale_view=='payment' else screens[2:]
        return ft.Column(controls=[ft.Row(wrap=True,controls=[
            button('Productos',lambda e:self._show_sale_view('cart')),
            button('Continuar al cobro',lambda e:self._show_sale_view('payment'),True,disabled=not self.cart),
            button('Historial de ventas',lambda e:self._show_sale_view('history'))]),*visible])

    def _show_sale_view(self,view):
        self.sale_view=view
        self.selected_sale=None
        self.render()

    def _remove_sale_line(self, product_id):
        self.cart=[line for line in self.cart if line.product_id!=product_id]
        if not self.cart:
            self.cart_location=None
        self.render()

    def _remove_payment(self, index):
        del self.payments[index]
        self.render()

    def _register_sale(self, location):
        if not self.cart: raise ValueError("Agregá productos")
        if not self.payments: raise ValueError("Importe Insuficiente")
        if location != self.cart_location: raise ValueError("El local seleccionado no coincide con el carrito")
        products={r["id"]:r for r in self.context["products"]}
        total=sum(x.quantity*products[x.product_id]["price_cents"] for x in self.cart)
        change=max(0,sum(p.amount_cents for p in self.payments)-total)
        sale_id=self.sales.register_sale(location,self.cart,self.payments)
        self.cart=[]; self.cart_location=None; self.payments=[]; self.selected_sale=None; self.sale_view='history'
        receipt=next(r["receipt_number"] for r in self.sales.sales() if r["id"]==sale_id)
        return f"Venta {sale_id}, comprobante {receipt}, total {format_cents(total)} · Vuelto entregado: {format_cents(change)}"

    def _pick_sale(self,row):
        self.selected_sale=row["id"]
        self.render()

    def _refunds(self):
        sales=self.sales.sales()
        sale=choices("Venta / comprobante",[{"id":r["id"],"name":r["receipt_number"]} for r in sales],self.selected_sale,320)
        sale.on_change=lambda e:self._choose_refund_sale(sale)
        if sale.value: self.selected_sale=int(sale.value)
        lines=self.sales.sale_lines(self.selected_sale) if self.selected_sale else []
        sale_line=choices("Detalle de venta",[{"id":r["id"],"name":f"{r['name']} · {r['quantity']} unidades"} for r in lines],width=320)
        qty=number_input("Cantidad a devolver","",150)
        condition=choices("Condición",[{"id":"VENDIBLE","name":"Vendible"},{"id":"DANADO","name":"Dañado / no vendible"}],width=230)
        method=choices("Medio de reintegro",[{"id":m,"name":PAYMENT_METHOD_LABELS[m]} for m in sorted(VALID_METHODS-{'OTRO'})],width=200)
        reason=text_input("Motivo","",260)
        def add():
            line_id=selected(sale_line,"detalle")
            quantity=required_int(qty.value,"Cantidad",True)
            original=next(r for r in lines if r["id"]==line_id)
            if quantity+sum(x.quantity for x in self.refund_lines if x.sale_line_id==line_id)>original['quantity']:
                raise ValueError("Supera la cantidad vendida")
            previous=sum(x.quantity for x in self.refund_lines if x.sale_line_id==line_id and x.condition==condition.value)
            self.refund_lines=[x for x in self.refund_lines if not (x.sale_line_id==line_id and x.condition==condition.value)]
            self.refund_lines.append(RefundLineInput(line_id,quantity+previous,condition.value))
        start,start_control,end,end_control=date_range_inputs(self.page,self.refund_filter.get("start", ""),self.refund_filter.get("end", ""))
        lookup=text_input("Comprobante o ID de venta",self.refund_filter.get("sale", ""),250)
        history=self.sales.refund_history(parse_visible_date(self.refund_filter.get("start")),
                                          parse_visible_date(self.refund_filter.get("end")),
                                          self.refund_filter.get("sale", ""))
        history_rows=[{"id":r["id"],"date":r["occurred_at"],"receipt_number":r["receipt_number"],
                       "sale_id":r["sale_id"],"location":r["location"],
                       "amount":format_cents(r["total_cents"]),
                       "method":r["refund_method"] or "Sin registrar"} for r in history]
        selected_refund=next((r for r in history if r["id"]==self.selected_refund),None)
        def apply_filter():
            new_filter={"start":start.value.strip(),"end":end.value.strip(),"sale":lookup.value.strip()}
            first,last=historical_range(new_filter["start"],new_filter["end"])
            self.sales.refund_history(first,last,new_filter["sale"])
            self.refund_filter=new_filter
            self.selected_refund=None
        controls=[panel("Devolución vinculada a una venta",ft.Row(wrap=True,controls=[sale]),
            ft.Row(wrap=True,controls=[sale_line,qty,condition,button("Agregar detalle",lambda e:self.execute(add,"Detalle agregado"))]),
            data_table([("sale_line_id","Detalle ID"),("quantity","Cantidad"),("condition","Condición")],
                       [{"sale_line_id":x.sale_line_id,"quantity":x.quantity,"condition":x.condition} for x in self.refund_lines]),
            ft.Row(wrap=True,controls=[method,reason,button("Registrar devolución",lambda e:self.execute(
                lambda:self._refund(selected(sale,"venta"),method.value,reason.value),"Devolución registrada"),True)])),
            panel("Historial de devoluciones",ft.Row(wrap=True,controls=[start_control,end_control,lookup,
                button("Buscar",lambda e:self.execute(apply_filter,"Historial actualizado"),True),
                button("Limpiar filtros",lambda e:self._clear_refund_filter())]),
                data_table([("date","Fecha"),("receipt_number","Comprobante"),("sale_id","Venta"),
                            ("location","Local"),("amount","Reintegrado"),("method","Medio de reintegro")],
                           history_rows,self._pick_refund,action_label="Ver detalle") if history_rows else
                ft.Text("No hay devoluciones para los filtros indicados.",color=MUTED))]
        if selected_refund:
            details=[{"code":r["code"],"product_name":r["product_name"],"quantity":r["quantity"],
                      "condition":"Vendible" if r["condition"]=="VENDIBLE" else "Dañado / merma",
                      "amount":format_cents(r["amount_cents"])}
                     for r in self.sales.refund_details(selected_refund["id"])]
            controls.append(panel(f"Detalle de devolución #{selected_refund['id']}",
                ft.Text(f"Comprobante {selected_refund['receipt_number']} · Venta #{selected_refund['sale_id']} · Motivo: {selected_refund['reason'] or 'Sin motivo indicado'}",color=MUTED),
                data_table([("code","Código"),("product_name","Producto"),("quantity","Cantidad"),
                            ("condition","Condición"),("amount","Reintegrado")],details,
                           state_columns=("condition",))))
        return ft.Column(controls=controls)

    def _pick_refund(self,row):
        self.selected_refund=row["id"]
        self.render()

    def _clear_refund_filter(self):
        self.refund_filter={}
        self.selected_refund=None
        self.render()

    def _choose_refund_sale(self,sale):
        self.selected_sale=selected(sale,"venta")
        self.refund_lines=[]
        self.render()

    def _refund(self,sale_id,method,reason):
        if not self.refund_lines: raise ValueError("Agregá detalles")
        result=self.sales.refund_sale(sale_id,self.refund_lines,method,reason)
        self.refund_lines=[]
        self.selected_refund=None
        self.refund_filter={}
        return result

    def _reports(self):
        report_types=[{"id":"revenue","name":"Ventas e ingresos"},
                      {"id":"product_margin","name":"Productos y margen"},
                      {"id":"stock_levels","name":"Existencias y mínimos"},
                      {"id":"rejected_packages","name":"Bultos rechazados y mermas"},
                      {"id":"inventory_needs","name":"Inventario y reposición sugerida"},
                      {"id":"logistics_performance","name":"Rendimiento logístico"}]
        report=choices("Reporte",report_types,self.report_key,280)
        start,start_control,end,end_control=date_range_inputs(self.page,self.report_filter.get("start",""),self.report_filter.get("end",""))
        local=choices("Local",[{"id":r["id"],"name":r["name"]+(" (inactivo)" if not r["active"] else "")}
            for r in self.context["locations"] if r["location_type"]=="LOCAL"],self.report_filter.get("location"),all_option=True)
        method=choices("Medio de pago",[{"id":m,"name":PAYMENT_METHOD_LABELS[m]} for m in sorted(VALID_METHODS-{'OTRO'})],
                       self.report_filter.get("method"),all_option=True, width=200)
        def configure_filters(event=None):
            current=report.value in ('stock_levels','inventory_needs')
            start_control.disabled=current
            end_control.disabled=current
            method.disabled=report.value!='revenue'
            if event is not None: self.page.update()
        report.on_change=configure_filters
        configure_filters()
        def run():
            key=report.value
            current=key in ('stock_levels','inventory_needs')
            start_iso,end_iso=(None,None) if current else historical_range(start.value,end.value)
            if start_iso and end_iso and start_iso>end_iso: raise ValueError("La fecha Desde debe ser anterior o igual a Hasta")
            location_value=optional_choice_value(local)
            method_value=optional_choice_value(method)
            loc=int(location_value) if location_value else None
            if key=="revenue": rows=self.reports.revenue(start_iso,end_iso,loc,method_value)
            elif key=="product_margin": rows=self.reports.product_margin(start_iso,end_iso,loc)
            elif key=="stock_levels": rows=self.reports.stock_levels(loc)
            elif key=="inventory_needs": rows=self.reports.inventory_needs(loc)
            elif key=="logistics_performance": rows=self.reports.logistics_performance(start_iso,end_iso,loc)
            else: rows=self.reports.rejected_packages(start_iso,end_iso,loc)
            self.report_key=key; self.report_rows=rows
            self.report_has_run=True
            self.report_filter.update(start=start.value.strip(),end=end.value.strip(),
                                      location=location_value,method=method_value)
        report_columns=[(key,report_field_label(key)) for key in self.report_rows[0]] if self.report_rows else []
        return ft.Column(controls=[panel("Filtros",ft.Row(wrap=True,controls=[report,start_control,end_control,local,method,
                    button("Consultar",lambda e:self.execute(run,"Reporte actualizado"),True)])),
             panel("Resultados",ft.Text("Importes en centavos. Fechas inclusivas. Existencias y reposición muestran el estado actual, sin filtro de fechas.",size=11,color=MUTED),
                   data_table(report_columns,self.report_rows) if self.report_rows else ft.Text(
                       "No hay resultados para los filtros elegidos." if self.report_has_run else "Consultá para ver resultados",color=MUTED),
                   ft.Row(controls=[button("Exportar CSV",lambda e:self._export("csv"),disabled=not self.report_rows),
                       button("Exportar PDF",lambda e:self._export("pdf"),disabled=not self.report_rows)]))])

    def _export(self,fmt):
        if not self.report_rows:
            self.notice("Exportación", "Consultá un reporte con resultados", True)
            return
        self.export_format=fmt
        self.file_picker.save_file(dialog_title="Guardar reporte",file_name=f"{REPORT_FILE_NAMES[self.report_key]}.{fmt}",
                                   file_type=ft.FilePickerFileType.CUSTOM,allowed_extensions=[fmt])

    def _export_result(self,event):
        if not event.path: return
        try:
            strategy=CSVExportStrategy() if self.export_format=="csv" else PDFExportStrategy()
            self.reports.export(self.report_key,self.report_rows,Path(event.path),strategy)
            self.notice("Reporte exportado",event.path)
        except (ValueError,RuntimeError,OSError) as exc:
            self.notice("No se pudo exportar",str(exc),True)


def launch(database_path=None):
    ft.app(target=lambda page: InventoryFletApp(page,database_path),view=ft.AppView.FLET_APP)
