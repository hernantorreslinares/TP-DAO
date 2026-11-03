"""Conversión de fechas visibles (DD-MM-AAAA) a fechas ISO de SQLite."""

from datetime import date, datetime, timezone, timedelta
import re


ARGENTINA = timezone(timedelta(hours=-3))


def business_today() -> date:
    return datetime.now(ARGENTINA).date()


def business_date_utc(value: str) -> date:
    return datetime.fromisoformat(str(value).replace(" ", "T")).replace(tzinfo=timezone.utc).astimezone(ARGENTINA).date()


def visible_business_datetime(value):
    """Muestra una marca SQLite UTC en horario de Argentina."""
    if not isinstance(value, str) or len(value) < 19:
        return visible_date(value)
    try:
        moment = datetime.fromisoformat(value.replace(" ", "T")).replace(tzinfo=timezone.utc)
        return moment.astimezone(ARGENTINA).strftime("%d-%m-%Y %H:%M:%S")
    except ValueError:
        return visible_date(value)


def parse_visible_date(value: str | None) -> str | None:
    """Devuelve AAAA-MM-DD para las consultas, o None si el filtro está vacío."""
    value = (value or "").strip()
    if not value:
        return None
    if not re.fullmatch(r"\d{2}-\d{2}-\d{4}", value):
        raise ValueError("La fecha debe tener formato DD-MM-AAAA")
    try:
        return datetime.strptime(value, "%d-%m-%Y").date().isoformat()
    except ValueError as exc:
        raise ValueError("Ingresá una fecha válida en formato DD-MM-AAAA") from exc


def historical_range(start, end):
    first=parse_visible_date(start)
    last=parse_visible_date(end)
    today=business_today().isoformat()
    if last and not first: raise ValueError("Seleccioná Desde antes de Hasta")
    if first and not last: raise ValueError("Completá Hasta para consultar el rango")
    if first and first>today or last and last>today:
        raise ValueError("No se permiten fechas futuras en consultas históricas")
    if first and last and last<first: raise ValueError("Hasta no puede ser anterior a Desde")
    return first,last


def visible_date(value):
    """Muestra fechas ISO y sus horas sin modificar el dato almacenado."""
    if not isinstance(value, str) or not re.match(r"^\d{4}-\d{2}-\d{2}(?:$|[ T])", value):
        return value
    try:
        return date.fromisoformat(value[:10]).strftime("%d-%m-%Y") + value[10:]
    except ValueError:
        return value
