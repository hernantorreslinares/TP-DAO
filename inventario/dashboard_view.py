"""Tablero Flet: presentación e interacción; los cálculos viven en el servicio."""

import asyncio
import sqlite3

import flet as ft

from .amount_format import format_cents
from .dashboard_service import DashboardService
from .date_format import parse_visible_date, visible_date
from .ui_flet import (panel, button, choices, date_input, data_table, state_cell,
                      optional_choice_value, INK, MUTED, ORANGE, GREEN, RED, LINE, WHITE)


class DashboardView:
    def __init__(self, app):
        self.app = app
        self.page = app.page
        self.service = DashboardService(app.inventory.database_path)
        self.view = "general"
        self.generation = 0
        self.data = None
        self.root = None

    def build(self):
        if self.root is None:
            self.local = choices("Sucursal",[],all_option=True)
            self.period = choices("Período",[
                {"id":"today","name":"Hoy"},{"id":"week","name":"Últimos 7 días"},
                {"id":"month","name":"Este mes"},{"id":"previous_month","name":"Mes anterior"},
                {"id":"custom","name":"Rango personalizado"}],"month")
            self.group = choices("Agrupar evolución",[{"id":"day","name":"Por día"},
                {"id":"week","name":"Por semana"},{"id":"month","name":"Por mes"}],"day")
            from .ui_flet import date_range_inputs
            self.start,self.start_control,self.end,self.end_control=date_range_inputs(self.page)
            self.custom = ft.Row(wrap=True,visible=False,controls=[self.start_control,self.end_control])
            for control in (self.local,self.period,self.group,self.end):
                control.on_change = self.refresh
            date_start_changed=self.start.on_change
            def on_start(event):
                date_start_changed(event)
                self.refresh(event)
            self.start.on_change=on_start
            self.filter_label = ft.Text(size=12,color=MUTED)
            self.body = ft.Column(spacing=16,horizontal_alignment=ft.CrossAxisAlignment.STRETCH)
            self.tabs = ft.Row(wrap=True,controls=[])
            self.root = ft.Column(spacing=16,horizontal_alignment=ft.CrossAxisAlignment.STRETCH,controls=[
                panel("Tu negocio, de un vistazo",ft.Row(wrap=True,controls=[self.local,self.period,self.group]),
                      self.custom,self.filter_label,button("Actualizar",self.refresh)),self.tabs,self.body])
        options = [ft.dropdown.Option("__todos__","Todas las sucursales")]
        options += [ft.dropdown.Option(str(r["id"]),r["name"] + (" (inactiva)" if not r["active"] else ""))
                    for r in self.app.context["locations"] if r["location_type"]=="LOCAL"]
        self.local.options = options
        if self.local.value not in {o.key for o in options}:
            self.local.value = "__todos__"
        self.refresh()
        return self.root

    def refresh(self, event=None):
        self.generation += 1
        generation = self.generation
        self.custom.visible = self.period.value=="custom"
        try:
            start,end = self.service.period(self.period.value,
                start=parse_visible_date(self.start.value) if self.custom.visible else None,
                end=parse_visible_date(self.end.value) if self.custom.visible else None)
            location = optional_choice_value(self.local)
            args = (start.isoformat(),end.isoformat(),int(location) if location else None,self.group.value)
        except ValueError as exc:
            self.body.controls = [panel("Revisá los filtros",ft.Text(str(exc),color=RED))]
            self.data = None
            self._update()
            return
        location_name = next(o.text for o in self.local.options if o.key==self.local.value)
        self.filter_label.value = f"{location_name} · {start:%d-%m-%Y} al {end:%d-%m-%Y} · Inventario y pendientes: actuales"
        self.body.controls = [ft.ProgressBar(color=ORANGE),ft.Text("Actualizando indicadores…",color=MUTED)]
        self.data = None
        self._tabs()
        self._update()
        self.page.run_task(self._load,generation,args)

    async def _load(self, generation, args):
        try:
            result = await asyncio.to_thread(self.service.snapshot,*args)
        except (ValueError,sqlite3.Error,OSError) as exc:
            if generation==self.generation and self.app.section=="dashboard":
                self.body.controls = [panel("No se pudo actualizar",ft.Text(str(exc),color=RED),button("Reintentar",self.refresh))]
                self._update()
            return
        if generation!=self.generation or self.app.section!="dashboard":
            return
        self.data = result
        self.show(self.view)

    def _update(self):
        if self.app._mounted:
            self.app._apply_responsive_layout()
            self.page.update()

    def _tabs(self):
        self.tabs.controls = [button(label,lambda e,k=key:self.show(k),self.view==key)
            for key,label in [("general","General"),("inventory","Inventario y reposición"),("logistics","Logística y actividad")]]

    def show(self, view):
        self.view = view
        self._tabs()
        if self.data is not None:
            self.body.controls = getattr(self,"_"+view)()
        self._update()

    @staticmethod
    def _grid(controls, columns=2):
        row = ft.Row(spacing=12,run_spacing=12,wrap=True,controls=controls,
                     vertical_alignment=ft.CrossAxisAlignment.START)
        row._dashboard_columns = columns
        return row

    @staticmethod
    def _kpi(title,value,detail,color=ORANGE,tooltip=None):
        return ft.Container(bgcolor=WHITE,border=ft.border.all(1,LINE),border_radius=14,padding=16,tooltip=tooltip,
            content=ft.Column(spacing=6,controls=[ft.Text(title,size=13,color=MUTED),
                ft.Text(str(value),size=25,weight=ft.FontWeight.BOLD,color=color),ft.Text(detail,size=12,color=MUTED)]))

    def _general(self):
        d,t = self.data,self.data["totals"]
        variation = "Sin comparación porcentual" if t["variation_percent"] is None else f"{'↑' if t['variation_percent']>=0 else '↓'} {abs(t['variation_percent']):.1f}% frente al período anterior"
        variation += f" · Diferencia {format_cents(t['difference_cents'])}"
        margin = "Porcentaje no aplicable con ventas netas ≤ 0" if t["margin_percent"] is None else f"{t['margin_percent']:.1f}% de ventas netas"
        kpis = self._grid([
            self._kpi("Ventas netas",format_cents(t["net_cents"]),variation,tooltip="Ventas menos reintegros del período, aunque la venta original sea anterior."),
            self._kpi("Margen bruto estimado",format_cents(t["estimated_margin_cents"]),margin,
                      GREEN if t["estimated_margin_cents"]>=0 else RED, "Usa costos históricos. Una devolución dañada no recupera su costo."),
            self._kpi("Productos con stock crítico",d["below_minimum"],f"Bajo mínimo · {d['zero_stock']} sin stock. Cuenta producto/local.",RED),
            self._kpi("Bultos pendientes",d["states"].get("En tránsito",0)+d["states"].get("Recibido",0),
                      f"{d['states'].get('En tránsito',0)} en tránsito · {d['states'].get('Recibido',0)} recibidos sin verificar")],4)
        cash_in = sum(r["collections_cents"] for r in d["cash"])
        cash_out = sum(r["refunds_cents"] for r in d["cash"])
        finance_note = ft.Text(f"Ventas brutas {format_cents(t['gross_sales_cents'])} − devoluciones {format_cents(t['refunds_cents'])}. "
            f"Caja: cobros {format_cents(cash_in)} − reintegros {format_cents(cash_out)} = {format_cents(cash_in-cash_out)}. "
            f"Comparación: {visible_date(d['previous_start'])} al {visible_date(d['previous_end'])}.",size=12,color=MUTED)
        timeline = panel("Evolución de ventas netas",ft.Text("Importes en pesos · semanas desde el lunes; intervalos limitados al período elegido.",size=12,color=MUTED),
                         self._chart(d["timeline"],"date",line=True))
        ranking = panel("Productos más vendidos",data_table([("position","Puesto"),("product","Producto"),
            ("net_quantity","Unidades netas"),("net_cents","Importe neto")],d["ranking"],money_columns=("net_cents",)))
        branches = panel("Ventas por sucursal",self._branch_pie(d["branches"]),
            data_table([("location","Sucursal"),("net_cents","Ventas netas"),("share","Participación")],
                [{**r,"share":f"{r['participation_percent']:.1f}%" if r["participation_percent"] is not None else "No aplicable"} for r in d["branches"]],money_columns=("net_cents",)))
        comparison = self._grid([branches,ranking]) if optional_choice_value(self.local) is None else ranking
        return [kpis,finance_note,self._alerts(),timeline,comparison]

    def _chart(self, rows, label, line=False):
        if not rows or not any(r["net_cents"] for r in rows):
            return ft.Text("Sin importes netos para graficar en este período.",color=MUTED)
        values = [r["net_cents"]/100 for r in rows]
        low,high = min(0,min(values)),max(0,max(values))
        gap = max((high-low)*0.12,1)
        axis = ft.ChartAxis(labels=[ft.ChartAxisLabel(value=v,label=ft.Text(format_cents(round(v*100)),size=10))
                                   for v in (low,(low+high)/2,high)],labels_size=74)
        labels = [ft.ChartAxisLabel(value=i,label=ft.Text(visible_date(r[label]) if label=="date" else str(i+1),size=10))
                  for i,r in enumerate(rows) if i in {0,len(rows)//2,len(rows)-1} or not line]
        common = dict(height=225,min_y=low-gap,max_y=high+gap,animate=ft.Animation(0,ft.AnimationCurve.LINEAR),
                      left_axis=axis,bottom_axis=ft.ChartAxis(labels=labels,labels_size=28),
                      horizontal_grid_lines=ft.ChartGridLines(color=LINE,width=1),
                      tooltip_bgcolor="#172B4D",interactive=True)
        if line:
            return ft.LineChart(data_series=[ft.LineChartData(color=ORANGE,stroke_width=3,point=True,
                data_points=[ft.LineChartDataPoint(i,v,tooltip=f"{visible_date(rows[i][label])}: {format_cents(rows[i]['net_cents'])}")
                             for i,v in enumerate(values)])],min_x=0,max_x=max(1,len(rows)-1),**common)
        # Numeración de barras, con nombres completos en la tabla inferior.
        chart = ft.BarChart(bar_groups=[ft.BarChartGroup(x=i,bar_rods=[ft.BarChartRod(from_y=0,to_y=v,width=18,
            color=ORANGE if v>=0 else RED,tooltip=f"{i+1}. {rows[i][label]}: {format_cents(rows[i]['net_cents'])}")])
            for i,v in enumerate(values)],**common)
        if len(rows)>8:
            chart.width=len(rows)*60+90
            return ft.Row(scroll=ft.ScrollMode.AUTO,controls=[chart])
        return chart

    def _branch_pie(self, branches):
        if not branches:
            return ft.Text("Sin ventas netas para este período.",color=MUTED)
        if optional_choice_value(self.local) is not None:
            return ft.Text(f"{branches[0]['location']}: {format_cents(branches[0]['net_cents'])}",color=INK)
        total=sum(r["net_cents"] for r in branches)
        if total<=0 or any(r["net_cents"]<0 for r in branches):
            return ft.Text("La participación circular no aplica con un neto total no positivo o una sucursal con neto negativo. Consultá los importes en la tabla.",color=MUTED)
        palette=["#3469D4","#2A8A69","#E6A23C","#8D65B9","#DF6D68","#4D9FB8"]
        chart=ft.PieChart(width=230,height=230,center_space_radius=45,sections_space=2,
            sections=[ft.PieChartSection(value=r["net_cents"],color=palette[i%len(palette)],radius=83,
                title=f"{r['net_cents']*100/total:.0f}%",title_style=ft.TextStyle(color=WHITE,size=12,weight=ft.FontWeight.BOLD))
                for i,r in enumerate(branches) if r["net_cents"]>0])
        legend=ft.Column(spacing=7,controls=[ft.Row(wrap=True,controls=[ft.Container(width=11,height=11,bgcolor=palette[i%len(palette)],border_radius=3),
            ft.Text(f"{r['location']} · {r['net_cents']*100/total:.1f}% · {format_cents(r['net_cents'])}",size=12,color=INK)])
            for i,r in enumerate(branches) if r["net_cents"]>0])
        return ft.Row(wrap=True,controls=[chart,legend])

    def _alerts(self):
        d = self.data
        alerts = []
        for count,text,color,target in [
            (d["zero_stock"],"productos/locales sin stock",RED,"inventory"),
            (d["low_nonzero"],"productos/locales con stock positivo bajo mínimo",RED,"inventory"),
            (len(d["rejections"]),"bultos rechazados en órdenes aún pendientes",RED,"logistics"),
            (sum(r["status"]!="En tránsito" for r in d["waiting"]),"bultos pendientes de verificación o habilitación",ORANGE,"logistics")]:
            if count:
                alerts.append(ft.Row(wrap=True,controls=[ft.Icon(ft.Icons.INFO_OUTLINE,color=color,size=18),
                    ft.Text(f"{count} {text}",color=color),button("Revisar",lambda e,k=target:self.show(k))]))
        return panel("Requiere atención · estado actual",*(alerts or [ft.Text("No hay alertas operativas pendientes.",color=GREEN)]))

    def _inventory(self):
        rows = self.data["inventory"]
        controls = [panel("Existencias actuales",ft.Text("Solo productos y locales activos. El período no modifica estos saldos. El mínimo es por producto.",color=MUTED,size=12),
            data_table([("location","Sucursal"),("product","Producto"),("available_quantity","Disponible verificado"),
                        ("pending_quantity","Recibido pendiente"),("minimum_stock","Mínimo"),("stock_status","Estado")],
                       rows,self.app._open_stock,state_columns=("stock_status",),action_label="Ver existencias")),
            panel("Reposición sugerida",ft.Text("Para alcanzar el mínimo se descuenta lo ya solicitado y aún no habilitado. Revisá las cantidades antes de confirmar. CD: No administrado.",size=12,color=MUTED),
                data_table([("product","Producto"),("location","Sucursal"),("available_quantity","Disponible"),
                    ("minimum_stock","Mínimo"),("outstanding_quantity","Pendiente de abastecimiento"),
                    ("suggested_quantity","Cantidad sugerida"),("cd_availability","Disponibilidad CD"),("coverage","Estado")],
                    [r for r in rows if r["available_quantity"]<r["minimum_stock"]],
                    lambda r:self._prepare(r["location_id"]),action_label="Revisar reposición",
                    can_pick=lambda r:r["suggested_quantity"]>0,state_columns=("coverage",))),
            panel("Cómo se compone lo pendiente",ft.Text("Falta embalar incluye reemplazos de rechazos. Cada unidad aparece una vez; recibido pendiente no se suma de nuevo.",size=12,color=MUTED),
                data_table([("location","Sucursal"),("product","Producto"),("unpacked_quantity","Falta embalar / reenviar"),
                    ("preparing_quantity","En preparación"),("transit_quantity","En tránsito"),
                    ("verification_quantity","Por verificar / habilitar")],[r for r in rows if r["outstanding_quantity"]>0]))]
        return controls

    def _prepare(self, location_id):
        if self.app.order_lines:
            self.app.notice("Pedido en edición","Terminá o vaciá el pedido actual antes de cargar una sugerencia.",True)
            return
        rows = self.service.inventory(location_id)
        suggested = [r for r in rows if r["suggested_quantity"]>0]
        if not suggested:
            self.app.notice("Sin faltantes","Las necesidades ya están cubiertas. Actualizá el resumen.")
            return
        self.app.order_destination = location_id
        self.app.order_lines = [(r["product_id"],r["suggested_quantity"]) for r in suggested]
        self.app.suggested_stock_token = self.service.stock_token(rows)
        self.app.navigate("replenishments")

    def _logistics(self):
        d = self.data
        states = self._grid([self._kpi(state,d["states"].get(state,0),"Estado actual")
            for state in ("Preparado","Precintado","En tránsito","Recibido","Verificado","Rechazado")],3)
        transit = "Sin recepciones con fechas válidas" if d["transit_hours"] is None else f"{d['transit_hours']:.1f} horas · {d['timed_count']} recepciones"
        return [states,panel("Rendimiento logístico del período",ft.Text(f"Tránsito promedio: {transit}",color=INK),
            ft.Text("Despachos por fecha de despacho; recepciones por fecha de recepción; rechazos por su evento. Incluye recepciones rechazadas. No hay un plazo de demora configurado.",size=12,color=MUTED),
            data_table([("location","Sucursal"),("dispatched_count","Despachados"),("received_count","Recibidos"),
                        ("rejected_count","Rechazados"),("hours","Tránsito promedio")],
                       [{**r,"hours":f"{r['transit_hours']:.1f} h" if r["transit_hours"] is not None else "Sin datos"} for r in d["logistics"]])),
            panel("Bultos que requieren seguimiento",data_table([("identifier","Bulto"),("delivery_note","Remito"),
                ("location","Sucursal"),("status","Estado"),("dispatched_at","Despacho"),("received_at","Recepción")],
                d["waiting"],self._package,state_columns=("status",),action_label="Ver bulto")),
            panel("Rechazos en órdenes aún pendientes",data_table([("identifier","Bulto"),("delivery_note","Remito"),
                ("location","Sucursal"),("replenishment_id","Reposición")],d["rejections"],self._package,action_label="Ver bulto")),
            panel("Últimos movimientos del período",ft.Text("Hasta 30 eventos recientes. Los rechazos se muestran una vez y los cobros no duplican las ventas.",size=12,color=MUTED),
                data_table([("occurred_at","Fecha"),("kind","Operación"),("location","Sucursal"),("description","Descripción")],
                           d["activity"],self._activity,action_label="Ver detalle"))]

    def _package(self,row):
        self.app.navigate("packages")
        package = next((p for p in self.app.context["packages"] if p["id"]==row["id"]),None)
        if package:
            self.app._pick_package(package)

    def _activity(self,row):
        if row["section"]=="packages":
            self._package({"id":row["target_id"]})
        elif row["section"]=="sales":
            self.app.navigate("sales",sale_id=row["target_id"])
        else:
            self.app.refund_filter={}
            self.app.navigate("refunds")
            self.app._pick_refund({"id":row["target_id"]})
