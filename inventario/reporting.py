"""Cálculos y exportación intercambiable (Strategy) de reportes, sin UI."""

import csv
from html import escape
from abc import ABC, abstractmethod
from pathlib import Path

from .database import connect
from .date_format import visible_date
from .date_format import business_today
from datetime import date
from .report_dao import ReportDAO


# Nombres para mostrar y exportar; las claves internas de los cálculos no cambian.
REPORT_FIELD_LABELS = {
    "date": "Fecha", "location_id": "ID de local", "location": "Local",
    "method": "Medio de pago", "collections_cents": "Cobros (centavos)",
    "refunds_cents": "Reintegros (centavos)", "net_cents": "Neto (centavos)",
    "product_id": "ID de producto", "code": "Código", "name": "Producto",
    "sold_quantity": "Unidades vendidas", "returned_quantity": "Unidades devueltas",
    "net_quantity": "Unidades netas", "gross_sales_cents": "Ventas brutas (centavos)",
    "estimated_margin_cents": "Margen estimado (centavos)",
    "product": "Producto", "available_quantity": "Disponible verificado",
    "pending_quantity": "Pendiente de verificación", "minimum_stock": "Mínimo",
    "at_minimum": "En stock mínimo", "delivery_note": "Remito", "package": "Bulto",
    "received_date": "Fecha de recepción", "rejected_quantity": "Cantidad rechazada",
    "recorded_merma_quantity": "Merma registrada",
    "outstanding_quantity": "Pendiente de abastecimiento", "preparing_quantity": "En preparación",
    "transit_quantity": "En tránsito", "verification_quantity": "Por verificar o habilitar",
    "unpacked_quantity": "Falta embalar o reenviar", "suggested_quantity": "Cantidad sugerida",
    "cd_availability": "Disponibilidad CD", "stock_status": "Estado de stock", "coverage": "Cobertura",
    "dispatched_count": "Bultos despachados", "received_count": "Bultos recibidos",
    "rejected_count": "Bultos rechazados", "timed_count": "Recepciones con tiempo medido",
    "transit_hours": "Tránsito promedio (horas)",
}

PAYMENT_METHOD_LABELS = {
    "EFECTIVO": "Efectivo", "DEBITO": "Débito", "CREDITO": "Crédito",
    "TRANSFERENCIA": "Transferencia", "OTRO": "Otro",
}


def report_field_label(key: str) -> str:
    return REPORT_FIELD_LABELS.get(key, key)


def report_display_value(key: str, value):
    if key == 'transit_hours':
        return round(value,2) if value is not None else 'Sin datos'
    if key in ("date", "received_date"):
        return visible_date(value)
    if key == "method":
        return PAYMENT_METHOD_LABELS.get(value, value)
    if key == "at_minimum":
        return "Sí" if value else "No"
    return value


class ReportService:
    def __init__(self, database_path=None): self.database_path=database_path

    def _run(self, query, *args):
        if query in ('revenue','product_margin','rejected_packages'):
            start,end=args[:2]
            if start and end and start>end: raise ValueError('Hasta no puede ser anterior a Desde')
            if any(value and date.fromisoformat(value)>business_today() for value in (start,end)):
                raise ValueError('No se permiten fechas futuras en consultas históricas')
        with connect(self.database_path) as db:
            return [dict(row) for row in getattr(ReportDAO(db),query)(*args)]

    def revenue(self,start_date=None,end_date=None,location_id=None,method=None):
        return self._run("revenue",start_date,end_date,location_id,method)

    def product_margin(self,start_date=None,end_date=None,location_id=None):
        return self._run("product_margin",start_date,end_date,location_id)

    def stock_levels(self,location_id=None): return self._run("stock_levels",location_id)

    def rejected_packages(self,start_date=None,end_date=None,location_id=None):
        return self._run("rejected_packages",start_date,end_date,location_id)

    def inventory_needs(self,location_id=None):
        from .dashboard_service import DashboardService
        return DashboardService(self.database_path).inventory(location_id)

    def logistics_performance(self,start_date=None,end_date=None,location_id=None):
        from .dashboard_service import DashboardService
        return DashboardService(self.database_path).logistics(start_date,end_date,location_id)

    def export(self, report_name, rows, destination, strategy):
        if report_name not in {"revenue","product_margin","stock_levels","rejected_packages","inventory_needs","logistics_performance"}:
            raise ValueError("Reporte desconocido")
        strategy.export(rows,Path(destination))


class ExportStrategy(ABC):
    @abstractmethod
    def export(self, rows: list[dict], destination: Path) -> None: ...


class CSVExportStrategy(ExportStrategy):
    def export(self, rows, destination):
        destination.parent.mkdir(parents=True,exist_ok=True)
        fields=list(rows[0].keys()) if rows else []
        with destination.open("w",encoding="utf-8-sig",newline="") as handle:
            writer=csv.writer(handle)
            if fields:
                writer.writerow([report_field_label(field) for field in fields])
                writer.writerows([report_display_value(field,row.get(field)) for field in fields]
                                 for row in rows)


class PDFExportStrategy(ExportStrategy):
    def export(self, rows, destination):
        try:
            from reportlab.lib import colors
            from reportlab.lib.pagesizes import landscape, A4
            from reportlab.platypus import SimpleDocTemplate, LongTable, TableStyle, Paragraph, Spacer, PageBreak
            from reportlab.lib.styles import getSampleStyleSheet
        except ImportError as exc:
            raise RuntimeError("Exportación PDF requiere ReportLab: pip install reportlab") from exc
        destination.parent.mkdir(parents=True,exist_ok=True)
        fields=list(rows[0].keys()) if rows else []
        doc=SimpleDocTemplate(str(destination),pagesize=landscape(A4),leftMargin=28,rightMargin=28,topMargin=28,bottomMargin=28)
        styles=getSampleStyleSheet()
        cell_style=styles['BodyText'].clone('report_cell');cell_style.fontSize=8;cell_style.leading=11
        header_style=cell_style.clone('report_header');header_style.textColor=colors.white
        # Las tablas anchas se dividen en bloques con identificación repetida;
        # nunca se achica el texto hasta volverlo ilegible ni se cortan columnas.
        identity=[f for f in ('location','product','code') if f in fields][:2]
        remaining=[f for f in fields if f not in identity]
        size=6-len(identity)
        groups=[identity+remaining[i:i+size] for i in range(0,len(remaining),size)] if len(fields)>6 else [fields]
        story=[Paragraph("Reporte del sistema de inventario",styles["Title"]),Spacer(1,12)]
        if not rows:
            story.append(Paragraph("Sin resultados para los filtros seleccionados.",cell_style))
        else:
            for index,columns in enumerate(groups):
                if index: story.append(PageBreak())
                if len(groups)>1:
                    story.extend([Paragraph(f"Detalle {index+1} de {len(groups)} · mismas filas, distintas columnas",styles['Heading2']),Spacer(1,8)])
                data=[[Paragraph(escape(report_field_label(f)),header_style) for f in columns]]
                data.extend([[Paragraph(escape(str(report_display_value(f,row.get(f,'')) if row.get(f) is not None else 'Sin datos')),cell_style)
                              for f in columns] for row in rows])
                table=LongTable(data,repeatRows=1,colWidths=[doc.width/len(columns)]*len(columns))
                table.setStyle(TableStyle([("BACKGROUND",(0,0),(-1,0),colors.HexColor("#23415a")),
                    ("GRID",(0,0),(-1,-1),0.35,colors.grey),("VALIGN",(0,0),(-1,-1),"TOP"),
                    ("TOPPADDING",(0,0),(-1,-1),7),("BOTTOMPADDING",(0,0),(-1,-1),7)]))
                story.append(table)
        doc.build(story)
