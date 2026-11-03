"""Indicadores y políticas del tablero, independientes de Flet."""

from contextlib import closing
from datetime import date, datetime, timedelta, timezone

from .database import connect
from .date_format import ARGENTINA, business_today
from .dashboard_dao import DashboardDAO
from .report_dao import ReportDAO


class DashboardService:
    def __init__(self, database_path=None):
        self.database_path = database_path

    @staticmethod
    def period(preset="month", today=None, start=None, end=None):
        today = today or business_today()
        if preset == "today":
            return today, today
        if preset == "week":
            return today-timedelta(days=6), today
        if preset == "month":
            return today.replace(day=1), today
        if preset == "previous_month":
            last = today.replace(day=1)-timedelta(days=1)
            return last.replace(day=1), last
        if preset != "custom":
            raise ValueError("Período desconocido")
        try:
            start, end = date.fromisoformat(start), date.fromisoformat(end)
        except (TypeError, ValueError) as exc:
            raise ValueError("Completá ambas fechas con valores válidos") from exc
        if start > end:
            raise ValueError("Desde debe ser anterior o igual a Hasta")
        if end > today:
            raise ValueError("No se permiten fechas futuras en consultas históricas")
        # Un tablero interactivo no debe construir millones de puntos por error.
        if (end-start).days > 3660:
            raise ValueError("El rango del tablero no puede superar diez años")
        return start, end

    @staticmethod
    def utc_bounds(start, end):
        def utc(day):
            return datetime.combine(day, datetime.min.time(), ARGENTINA).astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
        return utc(start), utc(end+timedelta(days=1))

    @staticmethod
    def stock_token(rows):
        return {r["product_id"]: (r["available_quantity"], r["minimum_stock"], r["outstanding_quantity"])
                for r in rows}

    @staticmethod
    def inventory_rows(rows):
        for r in rows:
            available, minimum, pending = r["available_quantity"], r["minimum_stock"], r["outstanding_quantity"]
            r["suggested_quantity"] = max(0, minimum-available-pending)
            r["unpacked_quantity"] = max(0, pending-r["preparing_quantity"]-r["transit_quantity"]-r["verification_quantity"])
            r["cd_availability"] = "No administrado"
            r["stock_status"] = "Sin stock" if available == 0 else "Bajo mínimo" if available < minimum else "Normal"
            r["coverage"] = "Cubierto por reposición pendiente" if available < minimum and available+pending >= minimum else r["stock_status"]
        return rows

    def inventory(self, location_id=None):
        with closing(connect(self.database_path)) as db:
            return self.inventory_rows(DashboardDAO(db).inventory(location_id))

    def logistics(self, start_date=None, end_date=None, location_id=None):
        # Los reportes permiten filtros abiertos; el tablero siempre indica ambos extremos.
        start = date.fromisoformat(start_date) if start_date else date(1900,1,1)
        end = date.fromisoformat(end_date) if end_date else business_today()
        if start > end:
            raise ValueError("Desde debe ser anterior o igual a Hasta")
        with closing(connect(self.database_path)) as db:
            return DashboardDAO(db).logistics(*self.utc_bounds(start,end),location_id)

    def snapshot(self, start_date, end_date, location_id=None, grouping="day"):
        start,end = self.period("custom",start=start_date,end=end_date)
        if grouping not in ("day","week","month"):
            raise ValueError("Agrupación desconocida")
        days = (end-start).days+1
        previous_end = start-timedelta(days=1)
        previous_start = start-timedelta(days=days)
        with closing(connect(self.database_path)) as db:
            db.execute("BEGIN")  # Todas las tarjetas corresponden a la misma lectura.
            dao = DashboardDAO(db)
            args = (*self.utc_bounds(start,end),location_id)
            totals = dao.finance(*args)[0]
            previous = dao.finance(*self.utc_bounds(previous_start,previous_end),location_id)[0]
            timeline = dao.finance(*args,"day")
            branches = dao.finance(*args,"location")
            ranking = dao.finance(*args,"product")
            inventory = self.inventory_rows(dao.inventory(location_id))
            states = {r["status"]:r["quantity"] for r in dao.package_states(location_id)}
            waiting = dao.waiting_packages(location_id)
            rejections = dao.unresolved_rejections(location_id)
            logistics = dao.logistics(*args)
            activity = dao.activity(*args)
            cash = [dict(r) for r in ReportDAO(db).revenue(start.isoformat(),end.isoformat(),location_id)]
        totals["difference_cents"] = totals["net_cents"]-previous["net_cents"]
        totals["variation_percent"] = totals["difference_cents"]*100/previous["net_cents"] if previous["net_cents"]>0 else None
        totals["margin_percent"] = totals["estimated_margin_cents"]*100/totals["net_cents"] if totals["net_cents"]>0 else None
        for row in branches:
            row["participation_percent"] = row["net_cents"]*100/totals["net_cents"] if totals["net_cents"]>0 and all(b["net_cents"]>=0 for b in branches) else None
        for position,row in enumerate(ranking,1):
            row["position"] = position
        samples = sum(r["timed_count"] for r in logistics)
        return dict(start=start.isoformat(),end=end.isoformat(),previous_start=previous_start.isoformat(),
                    previous_end=previous_end.isoformat(),totals=totals,previous=previous,
                    timeline=self._timeline(timeline,start,end,grouping),branches=branches,ranking=ranking,
                    inventory=inventory,states=states,waiting=waiting,rejections=rejections,logistics=logistics,
                    transit_hours=sum((r["transit_hours"] or 0)*r["timed_count"] for r in logistics)/samples if samples else None,
                    timed_count=samples,activity=activity,cash=cash,
                    zero_stock=sum(r["available_quantity"]==0 for r in inventory),
                    below_minimum=sum(r["available_quantity"]<r["minimum_stock"] for r in inventory),
                    low_nonzero=sum(0<r["available_quantity"]<r["minimum_stock"] for r in inventory))

    @staticmethod
    def _timeline(rows,start,end,grouping):
        by_day = {r["date"]:r["net_cents"] for r in rows}
        buckets = {}
        current = start
        while current<=end:
            key = current.replace(day=1) if grouping=="month" else current-timedelta(days=current.weekday()) if grouping=="week" else current
            buckets[key] = buckets.get(key,0)+by_day.get(current.isoformat(),0)
            current += timedelta(days=1)
        return [{"date":k.isoformat(),"net_cents":v} for k,v in buckets.items()]
