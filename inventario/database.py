"""Inicialización y conexiones de la persistencia SQLite local."""

import sqlite3
from pathlib import Path

PACKAGE_DIR = Path(__file__).resolve().parent


def default_database_path() -> Path:
    return PACKAGE_DIR.parent / "data" / "inventario.sqlite3"


def connect(database_path: str | Path | None = None) -> sqlite3.Connection:
    path = Path(database_path) if database_path else default_database_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(path)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    return connection


def initialize_database(database_path: str | Path | None = None) -> Path:
    path = Path(database_path) if database_path else default_database_path()
    with connect(path) as connection:
        # Migración compatible con la primera versión del esquema: el control
        # estaba en el remito y se copia a cada bulto que pertenezca a él.
        tables = {row[0] for row in connection.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table'"
        )}
        if "packages" in tables:
            columns = {row[1] for row in connection.execute("PRAGMA table_info(packages)")}
            if "seal_check" not in columns:
                connection.execute("ALTER TABLE packages ADD COLUMN seal_check TEXT")
                note_columns = {row[1] for row in connection.execute("PRAGMA table_info(delivery_notes)")}
                if "seal_check" in note_columns:
                    connection.execute(
                        """UPDATE packages SET seal_check = (
                               SELECT seal_check FROM delivery_notes
                               WHERE delivery_notes.id = packages.delivery_note_id
                           )"""
                    )
            if "transition_actor" not in columns:
                connection.execute("ALTER TABLE packages ADD COLUMN transition_actor TEXT NOT NULL DEFAULT 'Operador local'")
            if "transition_note" not in columns:
                connection.execute("ALTER TABLE packages ADD COLUMN transition_note TEXT NOT NULL DEFAULT ''")
        if "delivery_notes" in tables:
            columns = {row[1] for row in connection.execute("PRAGMA table_info(delivery_notes)")}
            if "status" not in columns:
                connection.execute(
                    "ALTER TABLE delivery_notes ADD COLUMN status TEXT NOT NULL DEFAULT 'Preparado'"
                )
        connection.executescript((PACKAGE_DIR / "schema.sql").read_text(encoding="utf-8"))
        # Completa los saldos de bases creadas antes de los triggers de embalaje.
        connection.execute("""UPDATE replenishment_lines
            SET allocated_quantity = COALESCE((SELECT SUM(quantity) FROM package_lines
                WHERE replenishment_line_id = replenishment_lines.id), 0)""")
    return path
