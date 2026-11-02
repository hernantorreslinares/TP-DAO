"""Cálculos y exportación intercambiable (Strategy) de reportes, sin UI."""

import csv
from abc import ABC, abstractmethod
from pathlib import Path

from .database import connect
from .date_format import visible_date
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
}

PAYMENT_METHOD_LABELS = {
    "EFECTIVO": "Efectivo", "DEBITO": "Débito", "CREDITO": "Crédito",
    "TRANSFERENCIA": "Transferencia", "OTRO": "Otro",
}


def report_field_label(key: str) -> str:
    return REPORT_FIELD_LABELS.get(key, key)


def report_display_value(key: str, value):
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
        with connect(self.database_path) as db:
            return [dict(row) for row in getattr(ReportDAO(db),query)(*args)]

    def revenue(self,start_date=None,end_date=None,location_id=None,method=None):
        return self._run("revenue",start_date,end_date,location_id,method)

    def product_margin(self,start_date=None,end_date=None,location_id=None):
        return self._run("product_margin",start_date,end_date,location_id)

    def stock_levels(self,location_id=None): return self._run("stock_levels",location_id)

    def rejected_packages(self,start_date=None,end_date=None,location_id=None):
        return self._run("rejected_packages",start_date,end_date,location_id)

    def export(self, report_name, rows, destination, strategy):
        if report_name not in {"revenue","product_margin","stock_levels","rejected_packages"}:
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
            from reportlab.platypus import SimpleDocTemplate, Table, TableStyle, Paragraph, Spacer
            from reportlab.lib.styles import getSampleStyleSheet
        except ImportError as exc:
            raise RuntimeError("Exportación PDF requiere ReportLab: pip install reportlab") from exc
        destination.parent.mkdir(parents=True,exist_ok=True)
        fields=list(rows[0].keys()) if rows else []
        data=[[report_field_label(field) for field in fields]] + [
            [str(report_display_value(field,row.get(field,""))) for field in fields]
            for row in rows]
        doc=SimpleDocTemplate(str(destination),pagesize=landscape(A4))
        table=Table(data,repeatRows=1)
        table.setStyle(TableStyle([("BACKGROUND",(0,0),(-1,0),colors.HexColor("#23415a")),("TEXTCOLOR",(0,0),(-1,0),colors.white),
            ("GRID",(0,0),(-1,-1),0.35,colors.grey),("FONTSIZE",(0,0),(-1,-1),7),("VALIGN",(0,0),(-1,-1),"TOP")]));
        doc.build([Paragraph("Reporte del sistema de inventario",getSampleStyleSheet()["Title"]),Spacer(1,12),table])
