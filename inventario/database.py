"""Inicialización y conexiones de la persistencia SQLite local."""

import sqlite3
from contextvars import ContextVar
from contextlib import contextmanager
from pathlib import Path
from .identifiers import normalize_tax_id

PACKAGE_DIR = Path(__file__).resolve().parent
_demo_timestamp: ContextVar[str | None] = ContextVar("demo_timestamp", default=None)


class ManagedConnection(sqlite3.Connection):
    """Confirma o revierte la transacción y libera el archivo al salir del with."""

    def __exit__(self, exc_type, exc_value, traceback):
        try:
            return super().__exit__(exc_type, exc_value, traceback)
        finally:
            self.close()


@contextmanager
def demonstration_time(timestamp: str):
    """Fija el reloj SQL solo durante la generación de datos simulados.

    Afecta también los DEFAULT y triggers, sin alterar el historial después de
    insertarlo. El resto de la aplicación conserva el reloj de SQLite.
    """
    token = _demo_timestamp.set(timestamp)
    try:
        yield
    finally:
        _demo_timestamp.reset(token)


def default_database_path() -> Path:
    return PACKAGE_DIR.parent / "data" / "inventario.sqlite3"


def connect(database_path: str | Path | None = None) -> sqlite3.Connection:
    path = Path(database_path) if database_path else default_database_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(path, factory=ManagedConnection)
    frozen = _demo_timestamp.get()
    if frozen is not None:
        connection.create_function("datetime", 1, lambda value: frozen if value == "now" else None)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    return connection


def initialize_database(database_path: str | Path | None = None) -> Path:
    path = Path(database_path) if database_path else default_database_path()
    with connect(path) as connection:
        # La colisión debe resolverse manualmente antes de instalar el índice único.
        supplier_table = connection.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='suppliers'").fetchone()
        product_table = connection.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='products'").fetchone()
        if product_table:
            conflict = connection.execute("SELECT lower(trim(code)),group_concat(id) FROM products GROUP BY lower(trim(code)) HAVING count(*)>1 LIMIT 1").fetchone()
            if conflict:
                raise ValueError(f"Códigos de producto duplicados al ignorar mayúsculas: {conflict[0]} (IDs {conflict[1]}). Resolver antes de migrar.")
        if supplier_table:
            seen = {}
            for row in connection.execute("SELECT id,tax_id FROM suppliers ORDER BY id"):
                key = normalize_tax_id(row[1])
                if key in seen:
                    raise ValueError(f"CUIT duplicado tras normalizar: proveedores {seen[key]} y {row[0]} ({key})")
                seen[key] = row[0]
        movement_table = connection.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='inventory_movements'").fetchone()
        if movement_table:
            duplicate = connection.execute("""SELECT operation_id,product_id,COUNT(*) FROM inventory_movements
                WHERE operation_type='RECEPCION_VERIFICADA' GROUP BY operation_id,product_id HAVING COUNT(*)>1 LIMIT 1""").fetchone()
            if duplicate:
                raise ValueError(f"Recepción duplicada del bulto {duplicate[0]}, producto {duplicate[1]}; revisar antes de migrar")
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
            if "document_status" not in columns:
                connection.execute("ALTER TABLE delivery_notes ADD COLUMN document_status TEXT NOT NULL DEFAULT 'Pendiente'")
            if "document_verified_at" not in columns:
                connection.execute("ALTER TABLE delivery_notes ADD COLUMN document_verified_at TEXT")
            if "legacy_stock_exception" not in columns:
                connection.execute("ALTER TABLE delivery_notes ADD COLUMN legacy_stock_exception INTEGER NOT NULL DEFAULT 0")
        connection.executescript((PACKAGE_DIR / "schema.sql").read_text(encoding="utf-8"))
        # Completa los saldos de bases creadas antes de los triggers de embalaje.
        connection.execute("""UPDATE replenishment_lines
            SET allocated_quantity = COALESCE((SELECT SUM(quantity) FROM package_lines
                JOIN packages p ON p.id=package_lines.package_id
                WHERE replenishment_line_id = replenishment_lines.id AND p.status <> 'Rechazado'), 0)""")
        # Una migración anterior podía dejar Preparado en remitos ya despachados.
        connection.execute("""UPDATE delivery_notes SET status=CASE
            WHEN NOT EXISTS (SELECT 1 FROM packages p WHERE p.delivery_note_id=delivery_notes.id) THEN 'Preparado'
            WHEN EXISTS (SELECT 1 FROM packages p WHERE p.delivery_note_id=delivery_notes.id AND p.status='Preparado') THEN 'Preparado'
            WHEN EXISTS (SELECT 1 FROM packages p WHERE p.delivery_note_id=delivery_notes.id AND p.status='Precintado') THEN 'Precintado'
            WHEN EXISTS (SELECT 1 FROM packages p WHERE p.delivery_note_id=delivery_notes.id AND p.status='En tránsito') THEN 'En tránsito'
            WHEN EXISTS (SELECT 1 FROM packages p WHERE p.delivery_note_id=delivery_notes.id AND p.status='Recibido') THEN 'Recibido'
            WHEN EXISTS (SELECT 1 FROM packages p WHERE p.delivery_note_id=delivery_notes.id AND p.status='Verificado')
             AND EXISTS (SELECT 1 FROM packages p WHERE p.delivery_note_id=delivery_notes.id AND p.status='Rechazado') THEN 'Parcialmente rechazado'
            WHEN EXISTS (SELECT 1 FROM packages p WHERE p.delivery_note_id=delivery_notes.id AND p.status='Rechazado') THEN 'Rechazado'
            ELSE 'Verificado' END""")
        # Conserva recepciones históricas ya liberadas, sin duplicarlas al completar un remito antiguo.
        connection.execute("""UPDATE delivery_notes SET legacy_stock_exception=1
            WHERE document_status='Pendiente' AND EXISTS (
              SELECT 1 FROM packages p JOIN inventory_movements im ON im.operation_id=p.id
              WHERE p.delivery_note_id=delivery_notes.id AND im.operation_type='RECEPCION_VERIFICADA')
            AND EXISTS (SELECT 1 FROM packages p WHERE p.delivery_note_id=delivery_notes.id
              AND p.status NOT IN ('Verificado','Rechazado'))""")
        connection.execute("""UPDATE delivery_notes SET document_status='Verificado',
            document_verified_at=COALESCE(document_verified_at,received_at)
            WHERE document_status='Pendiente' AND status IN ('Verificado','Parcialmente rechazado')
              AND EXISTS (SELECT 1 FROM packages p JOIN inventory_movements im ON im.operation_id=p.id
                WHERE p.delivery_note_id=delivery_notes.id AND im.operation_type='RECEPCION_VERIFICADA')""")
        connection.execute("""UPDATE delivery_notes SET document_status='Rechazado',
            document_verified_at=COALESCE(document_verified_at,received_at)
            WHERE document_status='Pendiente' AND status='Rechazado'""")
        for row in connection.execute("SELECT id FROM replenishments WHERE status<>'CANCELADA'").fetchall():
            rid=row[0]
            requested=connection.execute("SELECT COALESCE(SUM(requested_quantity),0) FROM replenishment_lines WHERE replenishment_id=?",(rid,)).fetchone()[0]
            released=connection.execute("""SELECT COALESCE(SUM(im.quantity),0) FROM inventory_movements im
                JOIN packages p ON p.id=im.operation_id JOIN delivery_notes dn ON dn.id=p.delivery_note_id
                WHERE dn.replenishment_id=? AND im.operation_type='RECEPCION_VERIFICADA'""",(rid,)).fetchone()[0]
            progressed=connection.execute("""SELECT COUNT(*) FROM packages p JOIN delivery_notes dn ON dn.id=p.delivery_note_id
                WHERE dn.replenishment_id=? AND p.status IN ('En tránsito','Recibido','Verificado','Rechazado')""",(rid,)).fetchone()[0]
            packed=connection.execute("SELECT COUNT(*) FROM delivery_notes WHERE replenishment_id=?",(rid,)).fetchone()[0]
            status='CERRADA' if released>=requested else 'DESPACHADA' if progressed else 'PREPARANDO' if packed else 'BORRADOR'
            connection.execute("UPDATE replenishments SET status=? WHERE id=?",(status,rid))
    return path
