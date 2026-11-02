"""Formato local de números e importes para la presentación."""

import re


def group_digits(value: str) -> str:
    source = str(value)
    sign = "-" if "-" in source else ""
    digits = "".join(character for character in source if character.isdigit())
    if not digits:
        return sign
    return sign + f"{int(digits):,}".replace(",", ".")


def parse_grouped_int(value, name: str) -> int:
    text = str(value or "").strip()
    if not re.fullmatch(r"(?:\d+|\d{1,3}(?:\.\d{3})+)", text):
        raise ValueError(f"{name}: ingresá un entero")
    return int(text.replace(".", ""))


def format_money_input(value: str) -> str:
    """Agrupa miles mientras se escribe y admite coma para dos decimales."""
    text = str(value or "").replace("$", "").replace(" ", "")
    integer, separator, decimals = text.partition(",")
    integer = group_digits(integer) or ("0" if separator else "")
    if not separator:
        return integer
    return integer + "," + "".join(c for c in decimals if c.isdigit())[:2]


def money_to_cents(value, name: str, positive: bool = False) -> int:
    text = str(value or "").strip()
    if not re.fullmatch(r"(?:\d+|\d{1,3}(?:\.\d{3})+)(?:,\d{1,2})?", text):
        raise ValueError(f"{name}: ingresá un importe en pesos (ejemplo: 1.234,50)")
    integer, _, decimals = text.partition(",")
    cents = int(integer.replace(".", "")) * 100 + int(decimals.ljust(2, "0") or "0")
    if cents < (1 if positive else 0):
        raise ValueError(f"{name}: debe ser {'positivo' if positive else 'no negativo'}")
    return cents


def format_cents(cents: int, currency: bool = True) -> str:
    sign = "-" if cents < 0 else ""
    amount = abs(cents)
    integer = f"{amount // 100:,}".replace(",", ".")
    return f"{sign}{'$' if currency else ''}{integer},{amount % 100:02d}"
