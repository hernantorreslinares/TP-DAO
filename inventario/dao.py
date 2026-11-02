"""Punto de partida para repositorios DAO: consultas fuera del dominio/UI."""

import sqlite3
from typing import Any


class BaseDAO:
    def __init__(self, connection: sqlite3.Connection) -> None:
        self.connection = connection


class SalesDAO(BaseDAO):
    def refund_history(self, start_date: str | None = None, end_date: str | None = None,
                       sale_query: str = ""):
        clauses = []
        params = []
        if start_date:
            clauses.append("date(r.occurred_at, '-3 hours') >= ?")
            params.append(start_date)
        if end_date:
            clauses.append("date(r.occurred_at, '-3 hours') <= ?")
            params.append(end_date)
        if sale_query:
            clauses.append("(CAST(s.id AS TEXT) = ? OR instr(lower(rc.number), lower(?)) > 0)")
            params.extend((sale_query, sale_query))
        where = " WHERE " + " AND ".join(clauses) if clauses else ""
        return list(self.connection.execute("""SELECT r.id, r.sale_id, r.occurred_at,
            r.reason, r.total_cents, rc.number AS receipt_number, l.name AS location,
            (SELECT cm.method FROM cash_movements cm
             WHERE cm.refund_id = r.id AND cm.movement_type = 'REINTEGRO'
             ORDER BY cm.id LIMIT 1) AS refund_method
            FROM refunds r JOIN sales s ON s.id = r.sale_id
            JOIN receipts rc ON rc.sale_id = s.id
            JOIN locations l ON l.id = s.location_id""" + where +
            " ORDER BY r.occurred_at DESC, r.id DESC", params))

    def refund_details(self, refund_id: int):
        return list(self.connection.execute("""SELECT rl.id, rl.refund_id, rl.sale_line_id,
            p.code, p.name AS product_name, rl.quantity, rl.condition, rl.amount_cents
            FROM refund_lines rl JOIN sale_lines sl ON sl.id = rl.sale_line_id
            JOIN products p ON p.id = sl.product_id
            WHERE rl.refund_id = ? ORDER BY rl.id""", (refund_id,)))

    def sale(self, sale_id: int):
        return self.connection.execute("SELECT s.*,r.number receipt_number FROM sales s JOIN receipts r ON r.sale_id=s.id WHERE s.id=?", (sale_id,)).fetchone()

    def sale_lines(self, sale_id: int):
        return list(self.connection.execute("SELECT * FROM sale_lines WHERE sale_id=? ORDER BY id", (sale_id,)))

    def payments(self, sale_id: int):
        return list(self.connection.execute("SELECT * FROM payments WHERE sale_id=? ORDER BY id", (sale_id,)))

    def refunds(self, sale_id: int):
        return list(self.connection.execute("SELECT r.*,rl.sale_line_id,rl.quantity,rl.amount_cents,rl.condition FROM refunds r JOIN refund_lines rl ON rl.refund_id=r.id WHERE r.sale_id=? ORDER BY r.id,rl.id", (sale_id,)))


class LocationDAO(BaseDAO):
    def list_all(self, active_only: bool = False) -> list[sqlite3.Row]:
        query = "SELECT * FROM locations"
        if active_only:
            query += " WHERE active = 1"
        return list(self.connection.execute(query + " ORDER BY location_type, name"))

    def create(self, name: str, location_type: str, description: str = "") -> int:
        cursor = self.connection.execute(
            "INSERT INTO locations(name, location_type, description) VALUES (?, ?, ?)",
            (name, location_type, description),
        )
        return int(cursor.lastrowid)

    def update(self, location_id: int, name: str, description: str, active: bool) -> None:
        cursor = self.connection.execute(
            "UPDATE locations SET name=?, description=?, active=? WHERE id=?",
            (name, description, int(active), location_id),
        )
        if cursor.rowcount != 1:
            raise ValueError("Ubicación inexistente")


class CatalogDAO(BaseDAO):
    def list_categories(self) -> list[sqlite3.Row]:
        return list(self.connection.execute("SELECT * FROM categories ORDER BY id"))

    def create_category(self, name: str) -> int:
        cursor = self.connection.execute("INSERT INTO categories(name) VALUES (?)", (name,))
        return int(cursor.lastrowid)

    def update_category(self, category_id: int, name: str) -> None:
        self.connection.execute("UPDATE categories SET name=? WHERE id=?", (name, category_id))

    def create_supplier(self, tax_id: str, name: str, contact: str = "") -> int:
        cursor = self.connection.execute(
            "INSERT INTO suppliers(tax_id, name, contact) VALUES (?, ?, ?)",
            (tax_id, name, contact),
        )
        return int(cursor.lastrowid)

    def update_supplier(self, supplier_id: int, tax_id: str, name: str, contact: str, active: bool) -> None:
        cursor = self.connection.execute(
            "UPDATE suppliers SET tax_id=?, name=?, contact=?, active=? WHERE id=?",
            (tax_id, name, contact, int(active), supplier_id),
        )
        if cursor.rowcount != 1:
            raise ValueError("Proveedor inexistente")

    def list_products(self) -> list[sqlite3.Row]:
        return list(self.connection.execute("""SELECT p.*, c.name AS category_name
            FROM products p JOIN categories c ON c.id=p.category_id ORDER BY p.id"""))

    def update_product(self, product_id: int, product: dict[str, Any], supplier_ids: tuple[int, ...] = ()) -> None:
        with self.connection:
            cursor = self.connection.execute("""UPDATE products SET code=:code, name=:name,
                category_id=:category_id, price_cents=:price_cents,
                reference_cost_cents=:reference_cost_cents, minimum_stock=:minimum_stock,
                active=:active WHERE id=:id""", {**product, "id": product_id})
            if cursor.rowcount != 1:
                raise ValueError("Producto inexistente")
            self.connection.execute("DELETE FROM product_suppliers WHERE product_id=?", (product_id,))
            self.connection.executemany("INSERT INTO product_suppliers VALUES (?, ?)",
                                        [(product_id, sid) for sid in supplier_ids])

    def list_suppliers(self) -> list[sqlite3.Row]:
        return list(self.connection.execute("SELECT * FROM suppliers ORDER BY id"))

    def list_categories(self) -> list[sqlite3.Row]:
        return list(self.connection.execute("SELECT * FROM categories ORDER BY id"))

    def update_category(self, category_id: int, name: str) -> None:
        cursor = self.connection.execute("UPDATE categories SET name=? WHERE id=?", (name, category_id))
        if cursor.rowcount != 1:
            raise ValueError("Categoría inexistente")

    def update_supplier(self, supplier_id: int, tax_id: str, name: str, contact: str, active: bool = True) -> None:
        cursor = self.connection.execute("UPDATE suppliers SET tax_id=?, name=?, contact=?, active=? WHERE id=?",
                                         (tax_id, name, contact, int(active), supplier_id))
        if cursor.rowcount != 1:
            raise ValueError("Proveedor inexistente")

    def create_product(self, product: dict[str, Any], supplier_ids: tuple[int, ...] = ()) -> int:
        """Crea producto y asociaciones en una transacción; los UNIQUE controlan duplicados."""
        with self.connection:
            cursor = self.connection.execute(
                """INSERT INTO products
                   (code, name, category_id, price_cents, reference_cost_cents, minimum_stock)
                   VALUES (:code, :name, :category_id, :price_cents, :reference_cost_cents, :minimum_stock)""",
                product,
            )
            product_id = int(cursor.lastrowid)
            self.connection.executemany(
                "INSERT INTO product_suppliers(product_id, supplier_id) VALUES (?, ?)",
                [(product_id, supplier_id) for supplier_id in supplier_ids],
            )
        return product_id
