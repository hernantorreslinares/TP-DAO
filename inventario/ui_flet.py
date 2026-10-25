"""Presentación local Flet. No accede a SQLite: usa los servicios existentes."""

from datetime import date
from pathlib import Path
import sqlite3

import flet as ft

from .domain import PaymentInput, RefundLineInput, SaleLineInput
from .reporting import CSVExportStrategy, PDFExportStrategy, ReportService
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


def required_int(value, name, positive=False):
    try:
        result = int(value)
    except (ValueError, TypeError) as exc:
        raise ValueError(f"{name}: ingresá un entero") from exc
    if result < (1 if positive else 0):
        raise ValueError(f"{name}: debe ser {'positivo' if positive else 'no negativo'}")
    return result


def selected(control, name):
    return required_int(control.value, name, True)


def text_input(label, value="", width=200):
    return ft.TextField(label=label, value=str(value if value is not None else ""), width=width,
                        dense=True, border_color=LINE, focused_border_color=ORANGE)


def choices(label, rows, value=None, width=230, all_option=False, name_key="name"):
    opts = [ft.dropdown.Option("", "Todos")] if all_option else []
    opts += [ft.dropdown.Option(str(row["id"]), str(row[name_key])) for row in rows]
    keys = [option.key for option in opts]
    current = str(value) if value is not None else ("" if all_option else (keys[0] if keys else None))
    if current not in keys: current = keys[0] if keys else None
    return ft.Dropdown(label=label, options=opts, value=current, width=width, dense=True,
                       border_color=LINE, focused_border_color=ORANGE)


def button(label, action, primary=False, disabled=False):
    cls = ft.ElevatedButton if primary else ft.OutlinedButton
    return cls(label, on_click=action, disabled=disabled,
               style=ft.ButtonStyle(color=WHITE if primary else INK,
                                    bgcolor=ORANGE if primary else WHITE))


def heading(title, subtitle=""):
    return ft.Column(spacing=2, controls=[ft.Text(title, size=23, weight=ft.FontWeight.BOLD, color=INK),
                                          ft.Text(subtitle, size=12, color=MUTED)])


def panel(title, *controls):
    return ft.Container(
        width=float("inf"), bgcolor=WHITE, border=ft.border.all(1, LINE), border_radius=14, padding=18,
        content=ft.Column(spacing=12, controls=[ft.Text(title, size=16, weight=ft.FontWeight.BOLD, color=INK), *controls]),
    )


def state_cell(value):
    value = "" if value is None else str(value)
    if value in ("Verificado", "INTACTO", "En nivel"):
        fg, bg = GREEN, "#E8F3E9"
    elif value in ("Rechazado", "Parcialmente rechazado", "VIOLADO", "Bajo mínimo"):
        fg, bg = RED, "#FCEBE8"
    elif value in ("Recibido", "En tránsito", "Precintado"):
        fg, bg = "#82541C", "#FFF2DA"
    else:
        fg, bg = MUTED, BG
    return ft.Container(content=ft.Text(value, size=11, weight=ft.FontWeight.BOLD, color=fg),
                        bgcolor=bg, border_radius=8, padding=ft.padding.symmetric(5, 8))


def data_table(columns, rows, on_pick=None, state_columns=()):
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
        cells = []
        for key, _ in columns:
            value = row[key] if isinstance(row, dict) or hasattr(row, "keys") else getattr(row, key)
            cells.append(ft.DataCell(state_cell(value) if key in state_columns else ft.Text("" if value is None else str(value), size=12, color=INK)))
        if on_pick:
            cells.append(ft.DataCell(ft.TextButton("Seleccionar", on_click=lambda e, r=row: on_pick(r))))
        data_rows.append(ft.DataRow(cells=cells))
    grid = ft.DataTable(columns=labels, rows=data_rows, heading_row_color="#F0F4FA",
                        data_row_min_height=44, data_row_max_height=56, column_spacing=24,
                        divider_thickness=0.6, border_radius=8)
    return ft.Container(width=float("inf"), content=ft.Row(controls=[grid], scroll=ft.ScrollMode.AUTO))


class InventoryFletApp:
    def __init__(self, page, database_path=None):
        self.page = page
        self.inventory = InventoryService(database_path)
        self.sales = SalesService(database_path)
        self.reports = ReportService(database_path)
        self.section = "dashboard"
        self.edit_id = None
        self.selected_package = None
        self.selected_sale = None
        self.order_lines = []
        self.order_destination = None
        self.cart = []
        self.sale_location = None
        self.cart_location = None
        self.payments = []
        self.refund_lines = []
        self.report_rows = []
        self.report_key = "revenue"
        self.report_filter = {}
        self.export_format = "csv"
        self.root = None
        self.main_content = None
        self.nav_items = {}
        self._mounted = False
        self.file_picker = ft.FilePicker(on_result=self._export_result)
        page.overlay.append(self.file_picker)
        page.title = "Ventas e inventario"
        page.bgcolor = BG
        page.padding = 0
        page.theme_mode = ft.ThemeMode.LIGHT
        self.render()

    def notice(self, title, detail, error=False):
        dialog = ft.AlertDialog(modal=False, title=ft.Text(title, color=RED if error else INK),
                                content=ft.Text(str(detail)),
                                actions=[ft.TextButton("Cerrar", on_click=lambda e: self._close_dialog())])
        self.page.dialog = dialog
        dialog.open = True
        self.page.update()

    def _close_dialog(self):
        self.page.dialog.open = False
        self.page.update()

    def execute(self, fn, success="Operación realizada"):
        try:
            result = fn()
            self.render()
            detail = f" · ID {result}" if isinstance(result, int) else f" · {result}" if isinstance(result, str) else ""
            self.notice("Listo", f"{success}{detail}")
        except (ValueError, sqlite3.IntegrityError, RuntimeError, OSError) as exc:
            self.notice("No se pudo completar", str(exc), True)

    def navigate(self, section):
        self.section = section
        self.edit_id = None
        self.render()

    def render(self):
        locations = self.inventory.locations()
        local_rows = [r for r in locations if r["location_type"] == "LOCAL" and r["active"]]
        products = self.inventory.products()
        levels = self.reports.stock_levels()
        packages = self.inventory.packages()
        self.context = {"locations": locations, "locals": local_rows, "products": products,
                        "levels": levels, "packages": packages}
        if self.root is None:
            self._build_shell()
        self._update_navigation()
        title = next(label for label, key in SECTIONS if key == self.section)
        header = ft.Container(bgcolor=WHITE, padding=ft.padding.symmetric(17, 28),
            content=ft.Row(alignment=ft.MainAxisAlignment.SPACE_BETWEEN, controls=[
                heading(title, self._section_subtitle()),
                ft.Container(bgcolor=BG, border_radius=9, padding=ft.padding.symmetric(8, 11),
                    content=ft.Row(spacing=7, controls=[
                        ft.Icon(ft.Icons.CALENDAR_TODAY_OUTLINED, size=15, color=MUTED),
                        ft.Text(date.today().strftime("%d/%m/%Y"), color=MUTED, size=12)]))]))
        self.main_content.controls = [header,
            *([*self._summary(levels, packages)] if self.section == "dashboard" else []),
            *self._section_controls()]
        if not self._mounted:
            self.page.add(self.root)
            self._mounted = True
        self.page.update()

    def _build_shell(self):
        nav_controls = []
        for title, key in SECTIONS:
            item = ft.Container(
                content=ft.Row(spacing=11, controls=[
                    ft.Icon(self._section_icon(key), size=17, color="#A8B7CC"),
                    ft.Text(title, color="#D0D9E6"),
                ]),
                bgcolor=SIDEBAR, border_radius=8,
                padding=ft.padding.symmetric(10, 11),
                on_click=lambda e, section=key: self.navigate(section),
            )
            self.nav_items[key] = item
            nav_controls.append(item)
        sidebar = ft.Container(width=238, bgcolor=SIDEBAR,
            padding=ft.padding.symmetric(18, 12),
            content=ft.Column(scroll=ft.ScrollMode.AUTO, spacing=3, controls=[
                ft.Container(padding=ft.padding.only(left=9, top=10, bottom=18),
                    content=ft.Column(spacing=3, controls=[
                        ft.Row(spacing=9, controls=[
                            ft.Container(width=30, height=30, border_radius=9, bgcolor="#3469D4",
                                alignment=ft.alignment.center,
                                content=ft.Icon(ft.Icons.INVENTORY_2_OUTLINED, color=WHITE, size=18)),
                            ft.Text("GESTIÓN", color="#9DBBFF", size=11, weight=ft.FontWeight.BOLD)]),
                        ft.Text("Ventas e inventario", color=WHITE, size=17, weight=ft.FontWeight.BOLD),
                        ft.Text("Sistema de gestión local", color="#A8B7CC", size=10),
                    ])),
                ft.Divider(color="#314561"), *nav_controls,
            ]))
        self.main_content = ft.Column(expand=True, scroll=ft.ScrollMode.AUTO, spacing=15)
        self.root = ft.Row(expand=True, spacing=0, controls=[sidebar, self.main_content])

    def _update_navigation(self):
        for key, item in self.nav_items.items():
            active = key == self.section
            icon, label = item.content.controls
            item.bgcolor = "#29436B" if active else SIDEBAR
            item.border = ft.border.only(left=ft.BorderSide(3, "#6F9CFF")) if active else None
            icon.color = "#AFC8FF" if active else "#A8B7CC"
            label.color = WHITE if active else "#D0D9E6"
            label.weight = ft.FontWeight.BOLD if active else ft.FontWeight.NORMAL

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
        return [ft.Container(width=float("inf"), padding=ft.padding.symmetric(3, 24), content=builders[self.section]())]

    def _pick_edit(self, row):
        self.edit_id = row["id"]
        self.render()

    def _dashboard(self):
        low = [r for r in self.context["levels"] if r["at_minimum"]]
        waiting = [r for r in self.context["packages"] if r["status"] == "Recibido"]
        sales = self.sales.sales()
        today_sales = [r for r in sales if str(r["occurred_at"]).startswith(date.today().isoformat())]
        today_total = sum(r["total_cents"] for r in today_sales)
        quick = [
            button("Nueva venta", lambda e: self.navigate("sales"), True),
            button("Crear reposición", lambda e: self.navigate("replenishments")),
            button("Recibir bultos", lambda e: self.navigate("packages")),
            button("Ver reportes", lambda e: self.navigate("reports")),
        ]
        recent = sorted(sales, key=lambda r: r["id"], reverse=True)[:8]
        return ft.Column(spacing=18, controls=[
            ft.Container(padding=ft.padding.only(top=5), content=ft.Row(wrap=True, spacing=10, controls=[
                ft.Text("Accesos directos", size=15, weight=ft.FontWeight.BOLD, color=INK),
                *quick,
            ])),
            ft.Row(wrap=True, spacing=14, controls=[
                self._metric_card("Ventas de hoy", f"${today_total / 100:,.2f}", f"{len(today_sales)} operaciones"),
                self._metric_card("Productos activos", sum(bool(p["active"]) for p in self.context["products"]), "En el catálogo"),
                self._metric_card("Bajo mínimo", len(low), "Por local"),
                self._metric_card("Bultos por verificar", len(waiting), "Recibidos"),
            ]),
            panel("Atención de stock · seleccionar para consultar", data_table(
                [("location", "Local"), ("product", "Producto"), ("available_quantity", "Disponible"),
                 ("pending_quantity", "Pendiente"), ("minimum_stock", "Mínimo")], low[:20],
                lambda row: self._open_stock(row))),
            panel("Bultos recibidos por verificar · seleccionar para continuar", data_table(
                [("id", "ID"), ("identifier", "Bulto"), ("delivery_note", "Remito"),
                 ("status", "Estado")], waiting[:20], self._open_package, state_columns=("status",))),
            panel("Ventas recientes", data_table([("receipt_number", "Comprobante"), ("location", "Local"),
                 ("total_cents", "Total (centavos)"), ("occurred_at", "Fecha")], recent,
                 lambda row: self._open_sale(row))),
        ])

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
        self.selected_package = row["id"]
        self.navigate("packages")

    def _open_sale(self, row):
        self.selected_sale = row["id"]
        self.navigate("sales")

    def _catalog_table(self, rows, fields):
        return data_table(fields, rows, self._pick_edit)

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
            return self.inventory.create_location(name.value, kind.value, desc.value)
        return ft.Column(controls=[panel("Local o centro de distribución", ft.Row(wrap=True, controls=[name, kind, desc, active]),
                         ft.Row(controls=[button("Guardar", lambda e: self.execute(save), True),
                                          button("Nuevo", lambda e: self._clear_edit())])),
                         panel("Ubicaciones", self._catalog_table(rows, [("id","ID"),("name","Nombre"),
                               ("location_type","Tipo"),("description","Descripción"),("active","Activo")]))])

    def _clear_edit(self):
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
            return self.inventory.create_supplier(tax.value,name.value,contact.value)
        return ft.Column(controls=[panel("Proveedor", ft.Row(wrap=True, controls=[tax,name,contact,active]),
                         ft.Row(controls=[button("Guardar",lambda e:self.execute(save),True),button("Nuevo",lambda e:self._clear_edit())])),
                         panel("Proveedores",self._catalog_table(rows,[("id","ID"),("tax_id","CUIT"),("name","Razón social"),
                                                          ("contact","Contacto"),("active","Activo")]))])

    def _products(self):
        rows = self.context["products"]
        current = next((r for r in rows if r["id"] == self.edit_id), None)
        code=text_input("Código / SKU",current["code"] if current else "")
        name=text_input("Producto",current["name"] if current else "")
        category=choices("Categoría",self.inventory.categories(),current["category_id"] if current else None)
        price=text_input("Precio (centavos)",current["price_cents"] if current else "",170)
        cost=text_input("Costo de referencia (centavos)",current["reference_cost_cents"] if current else "",190)
        minimum=text_input("Mínimo",current["minimum_stock"] if current else "",110)
        supplier_ids=",".join(map(str,self.inventory.product_supplier_ids(current["id"]))) if current else ""
        suppliers=text_input("IDs de proveedores, separados por coma",supplier_ids,310)
        active=choices("Activo",[{"id":"1","name":"Sí"},{"id":"0","name":"No"}],current["active"] if current else "1",110)
        def save():
            ids=[required_int(part.strip(),"Proveedor",True) for part in (suppliers.value or "").split(",") if part.strip()]
            args=(code.value,name.value,selected(category,"categoría"),required_int(price.value,"Precio"),
                  required_int(cost.value,"Costo"),required_int(minimum.value,"Mínimo"))
            if current: return self.inventory.update_product(current["id"],*args,active=active.value=="1",supplier_ids=ids)
            return self.inventory.create_product(*args,supplier_ids=ids)
        return ft.Column(controls=[panel("Datos del producto", ft.Text("Completá los datos de catálogo y abastecimiento.",size=12,color=MUTED),
                         ft.Row(wrap=True,spacing=12,run_spacing=8,controls=[code,name,category,price]),
                         ft.Row(wrap=True,spacing=12,run_spacing=8,controls=[cost,minimum,suppliers,active]),
                         ft.Row(controls=[button("Guardar",lambda e:self.execute(save),True),button("Nuevo",lambda e:self._clear_edit())])),
                         panel("Productos",self._catalog_table(rows,[("id","ID"),("code","Código"),("name","Producto"),
                                         ("category_name","Categoría"),("price_cents","Precio ¢"),
                                         ("reference_cost_cents","Costo ¢"),("minimum_stock","Mínimo"),("active","Activo")]))])

    def _stock(self):
        loc=choices("Local",self.context["locals"],self.report_filter.get("stock_loc"),all_option=True)
        product=choices("Producto",self.context["products"],self.report_filter.get("stock_product"),all_option=True)
        def apply():
            self.report_filter["stock_loc"]=loc.value
            self.report_filter["stock_product"]=product.value
            self.render()
        rows=[{**r,"alert":"Bajo mínimo" if r["at_minimum"] else "En nivel"} for r in self.context["levels"]
              if (not loc.value or str(r["location_id"])==loc.value) and
                 (not product.value or str(r["product_id"])==product.value)]
        return ft.Column(controls=[panel("Filtros de existencias",ft.Row(wrap=True,controls=[loc,product,button("Consultar",lambda e:apply(),True)])),
                          panel("Disponible significa stock verificado; pendiente aún no se vende",
                                data_table([("location","Local"),("code","Código"),("product","Producto"),
                                            ("available_quantity","Disponible"),("pending_quantity","Pendiente"),
                                            ("minimum_stock","Mínimo"),("alert","Alerta")],rows,state_columns=("alert",)))])

    def _replenishments(self):
        local=choices("Destino local",self.context["locals"],self.order_destination)
        product=choices("Producto",[r for r in self.context["products"] if r["active"]])
        quantity=text_input("Cantidad","",130)
        def add():
            self.order_destination = selected(local,"local")
            pid=selected(product,"producto")
            if any(x[0]==pid for x in self.order_lines): raise ValueError("El producto ya está agregado")
            self.order_lines.append((pid,required_int(quantity.value,"Cantidad",True)))
        def create():
            if not self.order_lines: raise ValueError("Agregá al menos un producto")
            result=self.inventory.create_replenishment(selected(local,"local"),self.order_lines)
            self.order_lines=[]
            return result
        names={r["id"]:r["name"] for r in self.context["products"]}
        lines=[{"product":names.get(pid,str(pid)),"quantity":qty} for pid,qty in self.order_lines]
        orders=self.inventory.replenishments()
        return ft.Column(controls=[panel("Nueva reposición desde el CD",ft.Row(wrap=True,controls=[local,product,quantity,
                                            button("Agregar producto",lambda e:self.execute(add,"Producto agregado")),
                                            button("Crear reposición",lambda e:self.execute(create,"Reposición creada"),True)]),
                                         data_table([("product","Producto"),("quantity","Cantidad")],lines)),
                                   panel("Órdenes de reposición",data_table([("id","ID"),("destination","Destino"),
                                        ("status","Estado"),("created_at","Fecha")],orders,state_columns=("status",)))])

    def _notes(self):
        orders=self.inventory.replenishments()
        order_options=[{"id":r["id"],"name":f"#{r['id']} · {r['destination']}"} for r in orders]
        order=choices("Reposición",order_options)
        number=text_input("Número de remito")
        notes=self.inventory.delivery_notes()
        return ft.Column(controls=[panel("Preparar remito",ft.Row(wrap=True,controls=[order,number,
                button("Crear remito",lambda e:self.execute(lambda:self.inventory.create_delivery_note(
                    selected(order,"reposición"),number.value),"Remito creado"),True)])),
                panel("Remitos y estado agregado",data_table([("id","ID"),("number","Remito"),
                    ("replenishment_id","Reposición"),("status","Estado"),
                    ("destination_location_id","Local ID")],notes,state_columns=("status",)))])

    def _packages(self):
        notes=self.inventory.delivery_notes()
        note=choices("Remito",[{"id":r["id"],"name":r["number"]} for r in notes])
        identifier=text_input("Identificador del bulto")
        packages=self.context["packages"]
        current=next((r for r in packages if r["id"]==self.selected_package),None)
        controls=[panel("Nuevo bulto",ft.Row(wrap=True,controls=[note,identifier,
                    button("Crear bulto",lambda e:self.execute(lambda:self.inventory.create_package(
                        selected(note,"remito"),identifier.value),"Bulto creado"),True)])),
                  panel("Bultos y control por precinto",ft.Text("Preparado → Precintado → En tránsito → Recibido → Verificado / Rechazado",size=12,color=MUTED),
                        data_table([("id","ID"),("identifier","Bulto"),("delivery_note","Remito"),
                                    ("status","Estado"),("seal_code","Precinto"),("seal_check","Control")],
                                   packages,self._pick_package,state_columns=("status","seal_check")))]
        if current:
            note_row=next(r for r in notes if r["id"]==current["delivery_note_id"])
            lines=self.inventory.replenishment_lines(note_row["replenishment_id"])
            line=choices("Línea de reposición",[{"id":r["id"],"name":f"{r['code']} {r['name']} · solicitado {r['requested_quantity']} / embalado {r['allocated_quantity']}"} for r in lines],width=380)
            qty=text_input("Cantidad","",130)
            seal=text_input("Código de precinto")
            status=current["status"]
            controls.append(panel(f"Bulto {current['identifier']} · {status}",
                ft.Row(wrap=True,controls=[line,qty,button("Agregar contenido",lambda e:self.execute(
                    lambda:self.inventory.add_package_line(current["id"],selected(line,"línea"),
                                                           required_int(qty.value,"Cantidad",True)),"Contenido agregado"),
                    disabled=status!="Preparado")]),
                ft.Row(wrap=True,controls=[seal,
                    button("Precintar",lambda e:self.execute(lambda:self._seal_package(current["id"],seal.value)),disabled=status!="Preparado"),
                    button("Despachar",lambda e:self.execute(lambda:self.inventory.dispatch_package(current["id"])),disabled=status!="Precintado"),
                    button("Recibir intacto",lambda e:self.execute(lambda:self.inventory.receive_package(current["id"],True)),disabled=status!="En tránsito"),
                    button("Recibir violado / rechazar",lambda e:self._confirm_reject(current["id"]),disabled=status!="En tránsito"),
                    button("Verificar",lambda e:self.execute(lambda:self.inventory.verify_package(current["id"])),
                           primary=True,disabled=status!="Recibido" or current["seal_check"]!="INTACTO")]),
                ft.Text("Contenido",weight=ft.FontWeight.BOLD),
                data_table([("name","Producto"),("quantity","Cantidad")],self.inventory.package_lines(current["id"])),
                ft.Text("Historial inmutable",weight=ft.FontWeight.BOLD),
                data_table([("status","Estado"),("occurred_at","Fecha"),("actor","Responsable"),("note","Nota")],
                           self.inventory.package_history(current["id"]),state_columns=("status",))))
        return ft.Column(controls=controls)

    def _pick_package(self,row):
        self.selected_package=row["id"]
        self.render()

    def _seal_package(self, package_id, seal):
        if not self.inventory.package_lines(package_id): raise ValueError("Agregá contenido antes de precintar")
        return self.inventory.seal_package(package_id,seal)

    def _confirm_reject(self, package_id):
        dialog=ft.AlertDialog(modal=True,title=ft.Text("Confirmar precinto violado"),
            content=ft.Text("El bulto quedará rechazado y sus unidades no estarán disponibles para vender."),
            actions=[ft.TextButton("Cancelar",on_click=lambda e:self._close_dialog()),
                     button("Confirmar rechazo",lambda e:self._reject(package_id),True)])
        self.page.dialog=dialog; dialog.open=True; self.page.update()

    def _reject(self,package_id):
        self._close_dialog()
        self.execute(lambda:self.inventory.receive_package(package_id,False),"Bulto rechazado")

    def _sales(self):
        local=choices("Local",self.context["locals"],self.sale_location)
        product=choices("Producto",[r for r in self.context["products"] if r["active"]])
        qty=text_input("Cantidad","",120)
        def add_line():
            pid=selected(product,"producto"); location=selected(local,"local")
            if self.cart and self.cart_location != location:
                raise ValueError("El carrito pertenece a otro local; completá esa venta antes de cambiar")
            self.sale_location=location
            quantity=required_int(qty.value,"Cantidad",True)
            if any(r.product_id==pid for r in self.cart): raise ValueError("Producto ya agregado")
            available=sum(r["available_quantity"] for r in self.inventory.stock(pid,location))
            if quantity>available: raise ValueError(f"Stock disponible: {available}")
            self.cart.append(SaleLineInput(pid,quantity))
            self.cart_location=location
        method=choices("Medio de pago",[{"id":m,"name":m} for m in sorted(VALID_METHODS)],width=190)
        amount=text_input("Importe en centavos","",170)
        reference=text_input("Referencia", "",180)
        def add_payment():
            self.payments.append(PaymentInput(method.value,required_int(amount.value,"Pago",True),reference.value))
        products={r["id"]:r for r in self.context["products"]}
        cart_rows=[{"product":products[x.product_id]["name"],"quantity":x.quantity,
                    "price":products[x.product_id]["price_cents"],
                    "subtotal":x.quantity*products[x.product_id]["price_cents"]} for x in self.cart]
        payment_rows=[{"method":p.method,"amount":p.amount_cents,"reference":p.reference} for p in self.payments]
        sales=self.sales.sales()
        return ft.Column(controls=[
            panel("Nueva venta",ft.Row(wrap=True,controls=[local,product,qty,
                button("Agregar producto",lambda e:self.execute(add_line,"Producto agregado"))]),
                data_table([("product","Producto"),("quantity","Cantidad"),("price","Precio ¢"),("subtotal","Subtotal ¢")],cart_rows)),
            panel("Cobros",ft.Row(wrap=True,controls=[method,amount,reference,
                button("Agregar pago",lambda e:self.execute(add_payment,"Pago agregado"))]),
                data_table([("method","Medio"),("amount","Centavos"),("reference","Referencia")],payment_rows),
                button("Registrar venta y emitir comprobante",lambda e:self.execute(
                    lambda:self._register_sale(selected(local,"local")),"Venta y comprobante creados"),True)),
            panel("Ventas y comprobantes",data_table([("id","ID"),("receipt_number","Comprobante"),
                    ("location","Local"),("total_cents","Total ¢"),("occurred_at","Fecha")],sales,self._pick_sale)),
            *([panel("Detalles de la venta seleccionada",data_table([("id","ID"),("name","Producto"),
                    ("quantity","Cantidad"),("unit_price_cents","Precio ¢"),("unit_cost_cents","Costo ¢")],
                    self.sales.sale_lines(self.selected_sale)))] if self.selected_sale else [])])

    def _register_sale(self, location):
        if not self.cart or not self.payments: raise ValueError("Agregá productos y pagos")
        if location != self.cart_location: raise ValueError("El local seleccionado no coincide con el carrito")
        products={r["id"]:r for r in self.context["products"]}
        total=sum(x.quantity*products[x.product_id]["price_cents"] for x in self.cart)
        if sum(p.amount_cents for p in self.payments)!=total:
            raise ValueError(f"Los pagos deben sumar {total} centavos")
        sale_id=self.sales.register_sale(location,self.cart,self.payments)
        self.cart=[]; self.cart_location=None; self.payments=[]; self.selected_sale=sale_id
        receipt=next(r["receipt_number"] for r in self.sales.sales() if r["id"]==sale_id)
        return f"Venta {sale_id}, comprobante {receipt}, total {total} centavos"

    def _pick_sale(self,row):
        self.selected_sale=row["id"]
        self.render()

    def _refunds(self):
        sales=self.sales.sales()
        sale=choices("Venta / comprobante",[{"id":r["id"],"name":r["receipt_number"]} for r in sales],self.selected_sale,320)
        if sale.value: self.selected_sale=int(sale.value)
        lines=self.sales.sale_lines(self.selected_sale) if self.selected_sale else []
        sale_line=choices("Detalle de venta",[{"id":r["id"],"name":f"{r['name']} · {r['quantity']} unidades"} for r in lines],width=320)
        qty=text_input("Cantidad a devolver","",150)
        condition=choices("Condición",[{"id":"VENDIBLE","name":"Vendible"},{"id":"DANADO","name":"Dañado / no vendible"}],width=230)
        method=choices("Medio de reintegro",[{"id":m,"name":m} for m in sorted(VALID_METHODS)],width=200)
        reason=text_input("Motivo","",260)
        def add():
            line_id=selected(sale_line,"detalle")
            quantity=required_int(qty.value,"Cantidad",True)
            original=next(r for r in lines if r["id"]==line_id)
            if quantity>original["quantity"]: raise ValueError("Supera la cantidad vendida")
            if any(x.sale_line_id==line_id for x in self.refund_lines): raise ValueError("Detalle ya agregado")
            self.refund_lines.append(RefundLineInput(line_id,quantity,condition.value))
        return ft.Column(controls=[panel("Devolución vinculada a una venta",ft.Row(wrap=True,controls=[sale,
            button("Cargar detalles",lambda e:self._choose_refund_sale(sale))]),
            ft.Row(wrap=True,controls=[sale_line,qty,condition,button("Agregar detalle",lambda e:self.execute(add,"Detalle agregado"))]),
            data_table([("sale_line_id","Detalle ID"),("quantity","Cantidad"),("condition","Condición")],
                       [{"sale_line_id":x.sale_line_id,"quantity":x.quantity,"condition":x.condition} for x in self.refund_lines]),
            ft.Row(wrap=True,controls=[method,reason,button("Registrar devolución",lambda e:self.execute(
                lambda:self._refund(selected(sale,"venta"),method.value,reason.value),"Devolución registrada"),True)]))])

    def _choose_refund_sale(self,sale):
        self.selected_sale=selected(sale,"venta")
        self.refund_lines=[]
        self.render()

    def _refund(self,sale_id,method,reason):
        if not self.refund_lines: raise ValueError("Agregá detalles")
        result=self.sales.refund_sale(sale_id,self.refund_lines,method,reason)
        self.refund_lines=[]
        return result

    def _reports(self):
        report_types=[{"id":"revenue","name":"Ventas e ingresos"},
                      {"id":"product_margin","name":"Productos y margen"},
                      {"id":"stock_levels","name":"Existencias y mínimos"},
                      {"id":"rejected_packages","name":"Bultos rechazados y mermas"}]
        report=choices("Reporte",report_types,self.report_key,280)
        start=text_input("Desde AAAA-MM-DD",self.report_filter.get("start",""),170)
        end=text_input("Hasta AAAA-MM-DD",self.report_filter.get("end",""),170)
        local=choices("Local",self.context["locals"],self.report_filter.get("location"),all_option=True)
        method=choices("Medio de pago",[{"id":m,"name":m} for m in sorted(VALID_METHODS)],
                       self.report_filter.get("method"),all_option=True, width=200)
        def run():
            key=report.value
            for value in (start.value,end.value):
                if value: date.fromisoformat(value)
            if start.value and end.value and start.value>end.value: raise ValueError("Fechas fuera de orden")
            loc=int(local.value) if local.value else None
            if key=="revenue": rows=self.reports.revenue(start.value or None,end.value or None,loc,method.value or None)
            elif key=="product_margin": rows=self.reports.product_margin(start.value or None,end.value or None,loc)
            elif key=="stock_levels": rows=self.reports.stock_levels(loc)
            else: rows=self.reports.rejected_packages(start.value or None,end.value or None,loc)
            self.report_key=key; self.report_rows=rows
            self.report_filter.update(start=start.value,end=end.value,location=local.value,method=method.value)
            self.render()
        report_columns=[(key,key.replace("_"," ").capitalize()) for key in self.report_rows[0]] if self.report_rows else []
        return ft.Column(controls=[panel("Filtros",ft.Row(wrap=True,controls=[report,start,end,local,method,
                    button("Consultar",lambda e:self.execute(run,"Reporte actualizado"),True)])),
             panel("Resultados",ft.Text("Importes en centavos. Fechas inclusivas.",size=11,color=MUTED),
                   data_table(report_columns,self.report_rows) if self.report_rows else ft.Text("Consultá para ver resultados",color=MUTED),
                   ft.Row(controls=[button("Exportar CSV",lambda e:self._export("csv"),disabled=not self.report_rows),
                       button("Exportar PDF",lambda e:self._export("pdf"),disabled=not self.report_rows)]))])

    def _export(self,fmt):
        if not self.report_rows:
            self.notice("Exportación", "Consultá un reporte con resultados", True)
            return
        self.export_format=fmt
        self.file_picker.save_file(dialog_title="Guardar reporte",file_name=f"{self.report_key}.{fmt}",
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
