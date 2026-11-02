"""Normalización de identificadores usados por el catálogo."""

import re


def normalize_tax_id(value: str) -> str:
    result = re.sub(r"[\s.\-]", "", str(value or "")).upper()
    if not result:
        raise ValueError("CUIT es obligatorio")
    return result
