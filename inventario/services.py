"""Casos de uso de catálogo y logística, independientes de la interfaz."""

from datetime import datetime
import sqlite3
from typing import Iterable

from .database import connect
from .domain import PackageStatus, state_for


def _required(value: str, label: str) -> str:
    value = value.strip()
    if not value:
        raise ValueError(f"{label} es obligatorio")
    return value


class InventoryService:
    def __init__(self, database_path=None):
        self.database_path = database_path

    def _db(self):
        return connect(self.database_path)

    def create_location(self, name: str, location_type: str, description: str = "") -> int:
        if location_type not in ("CD", "LOCAL"):
            raise ValueError("Tipo de ubicación inválido")
        name = _required(name, "Nombre")
        with self._db() as db:
            cur = db.execute("INSERT INTO locations(name,location_type,description) VALUES (?,?,?)",
                             (name, location_type, description.strip()))
            return cur.lastrowid

    def update_location(self, location_id: int, name: str, description: str = "", active: bool = True) -> None:
        with self._db() as db:
            cur = db.execute("UPDATE locations SET name=?,description=?,active=? WHERE id=?",
                             (_required(name, "Nombre"), description.strip(), int(active), location_id))
            if cur.rowcount != 1: raise ValueError("Ubicación inexistente")

    def locations(self, active_only: bool = False) -> list[sqlite3.Row]:
        with self._db() as db:
            return list(db.execute("SELECT * FROM locations" + (" WHERE active=1" if active_only else "") + " ORDER BY location_type,name"))

    def create_category(self, name: str) -> int:
        with self._db() as db:
            return db.execute("INSERT INTO categories(name) VALUES (?)", (_required(name, "Nombre"),)).lastrowid

    def update_category(self, category_id: int, name: str) -> None:
        with self._db() as db:
            cur = db.execute("UPDATE categories SET name=? WHERE id=?", (_required(name, "Nombre"), category_id))
            if not cur.rowcount: raise ValueError("Categoría inexistente")

    def categories(self) -> list[sqlite3.Row]:
        with self._db() as db: return list(db.execute("SELECT * FROM categories ORDER BY name"))

    def create_supplier(self, tax_id: str, name: str, contact: str = "", active: bool = True) -> int:
        with self._db() as db:
            return db.execute("INSERT INTO suppliers(tax_id,name,contact,active) VALUES (?,?,?,?)",
                              (_required(tax_id, "CUIT"), _required(name, "Razón social"), contact.strip(), int(active))).lastrowid

    def update_supplier(self, supplier_id: int, tax_id: str, name: str, contact: str = "", active: bool = True) -> None:
        with self._db() as db:
            cur = db.execute("UPDATE suppliers SET tax_id=?,name=?,contact=?,active=? WHERE id=?",
                             (_required(tax_id, "CUIT"), _required(name, "Razón social"), contact.strip(), int(active), supplier_id))
            if not cur.rowcount: raise ValueError("Proveedor inexistente")

    def suppliers(self) -> list[sqlite3.Row]:
        with self._db() as db: return list(db.execute("SELECT * FROM suppliers ORDER BY name"))

    def create_product(self, code: str, name: str, category_id: int, price_cents: int,
                       reference_cost_cents: int, minimum_stock: int, supplier_ids: Iterable[int] = ()) -> int:
        self._validate_amounts(price_cents, reference_cost_cents, minimum_stock)
        with self._db() as db:
            cur = db.execute("""INSERT INTO products(code,name,category_id,price_cents,reference_cost_cents,minimum_stock)
                VALUES (?,?,?,?,?,?)""", (_required(code, "Código"), _required(name, "Nombre"), category_id,
                                         price_cents, reference_cost_cents, minimum_stock))
            product_id = cur.lastrowid
            db.executemany("INSERT INTO product_suppliers VALUES (?,?)", [(product_id, sid) for sid in supplier_ids])
            return product_id

    def update_product(self, product_id: int, code: str, name: str, category_id: int, price_cents: int,
                       reference_cost_cents: int, minimum_stock: int, active: bool = True,
                       supplier_ids: Iterable[int] = ()) -> None:
        self._validate_amounts(price_cents, reference_cost_cents, minimum_stock)
        with self._db() as db:
            cur = db.execute("""UPDATE products SET code=?,name=?,category_id=?,price_cents=?,reference_cost_cents=?,minimum_stock=?,active=? WHERE id=?""",
                             (_required(code,"Código"),_required(name,"Nombre"),category_id,price_cents,reference_cost_cents,minimum_stock,int(active),product_id))
            if not cur.rowcount: raise ValueError("Producto inexistente")
            db.execute("DELETE FROM product_suppliers WHERE product_id=?", (product_id,))
            db.executemany("INSERT INTO product_suppliers VALUES (?,?)", [(product_id,sid) for sid in supplier_ids])

    @staticmethod
    def _validate_amounts(*values):
        if any(not isinstance(v, int) or v < 0 for v in values): raise ValueError("Precios, costos y mínimo deben ser enteros no negativos")

    def products(self) -> list[sqlite3.Row]:
        with self._db() as db: return list(db.execute("SELECT p.*,c.name category_name FROM products p JOIN categories c ON c.id=p.category_id ORDER BY p.name"))

    def product_supplier_ids(self, product_id: int) -> list[int]:
        with self._db() as db:
            return [row[0] for row in db.execute("SELECT supplier_id FROM product_suppliers WHERE product_id=? ORDER BY supplier_id", (product_id,))]

    def stock(self, product_id: int | None = None, location_id: int | None = None) -> list[sqlite3.Row]:
        sql = """SELECT b.*,p.code,p.name product_name,l.name location_name FROM inventory_balances b
                 JOIN products p ON p.id=b.product_id JOIN locations l ON l.id=b.location_id WHERE 1=1"""
        args = []
        if product_id is not None: sql += " AND b.product_id=?"; args.append(product_id)
        if location_id is not None: sql += " AND b.location_id=?"; args.append(location_id)
        with self._db() as db: return list(db.execute(sql + " ORDER BY l.name,p.name", args))

    def create_replenishment(self, destination_location_id: int, lines: Iterable[tuple[int, int]]) -> int:
        lines = list(lines)
        if not lines or any(qty <= 0 for _, qty in lines) or len({pid for pid,_ in lines}) != len(lines):
            raise ValueError("La reposición requiere productos únicos y cantidades positivas")
        with self._db() as db:
            dc = db.execute("SELECT id FROM locations WHERE location_type='CD'").fetchone()
            dest = db.execute("SELECT location_type FROM locations WHERE id=? AND active=1", (destination_location_id,)).fetchone()
            if dc is None or dest is None or dest[0] != "LOCAL": raise ValueError("Debe existir un CD y el destino debe ser un local activo")
            cur = db.execute("INSERT INTO replenishments(origin_location_id,destination_location_id) VALUES (?,?)", (dc[0],destination_location_id))
            rid=cur.lastrowid
            db.executemany("INSERT INTO replenishment_lines(replenishment_id,product_id,requested_quantity) VALUES (?,?,?)",[(rid,p,q) for p,q in lines])
            return rid

    def create_delivery_note(self, replenishment_id: int, number: str) -> int:
        with self._db() as db:
            order=db.execute("SELECT origin_location_id,destination_location_id FROM replenishments WHERE id=?",(replenishment_id,)).fetchone()
            if order is None: raise ValueError("Reposición inexistente")
            return db.execute("INSERT INTO delivery_notes(number,replenishment_id,origin_location_id,destination_location_id) VALUES (?,?,?,?)",
                              (_required(number,"Número de remito"),replenishment_id,order[0],order[1])).lastrowid

    def create_package(self, delivery_note_id: int, identifier: str) -> int:
        with self._db() as db:
            return db.execute("INSERT INTO packages(delivery_note_id,identifier) VALUES (?,?)",(delivery_note_id,_required(identifier,"Identificador de bulto"))).lastrowid

    def add_package_line(self, package_id: int, replenishment_line_id: int, quantity: int) -> None:
        if quantity <= 0: raise ValueError("Cantidad debe ser positiva")
        with self._db() as db:
            db.execute("""INSERT INTO package_lines(package_id,replenishment_line_id,quantity)
                VALUES (?,?,?) ON CONFLICT(package_id,replenishment_line_id)
                DO UPDATE SET quantity=package_lines.quantity+excluded.quantity""",
                (package_id,replenishment_line_id,quantity))

    def _transition(self, db, package_id: int, target: PackageStatus, actor: str, note: str = ""):
        row=db.execute("SELECT status,delivery_note_id FROM packages WHERE id=?",(package_id,)).fetchone()
        if row is None: raise ValueError("Bulto inexistente")
        current=PackageStatus(row[0]); state_for(current).transition(target)
        db.execute("UPDATE packages SET status=?,transition_actor=?,transition_note=? WHERE id=?",
                   (target.value,actor.strip() or "Operador local",note,package_id))

    def seal_package(self, package_id: int, seal_code: str, actor: str="Operador local"):
        with self._db() as db:
            row=db.execute("SELECT status FROM packages WHERE id=?",(package_id,)).fetchone()
            if row is None: raise ValueError("Bulto inexistente")
            state_for(PackageStatus(row[0])).transition(PackageStatus.SEALED)
            db.execute("UPDATE packages SET seal_code=?,sealed_at=datetime('now') WHERE id=?",(_required(seal_code,"Precinto"),package_id))
            self._transition(db,package_id,PackageStatus.SEALED,actor)

    def dispatch_package(self, package_id: int, actor: str="Operador local"):
        with self._db() as db:
            db.execute("UPDATE packages SET dispatched_at=datetime('now') WHERE id=?",(package_id,))
            self._transition(db,package_id,PackageStatus.IN_TRANSIT,actor)

    def receive_package(self, package_id: int, seal_intact: bool, actor: str="Operador local"):
        with self._db() as db:
            target=PackageStatus.RECEIVED
            row=db.execute("SELECT status FROM packages WHERE id=?",(package_id,)).fetchone()
            if row is None: raise ValueError("Bulto inexistente")
            state_for(PackageStatus(row[0])).transition(target)
            db.execute("UPDATE packages SET seal_check=?,received_at=datetime('now') WHERE id=?",("INTACTO" if seal_intact else "VIOLADO",package_id))
            self._transition(db,package_id,target,actor,"Precinto intacto" if seal_intact else "Precinto violado")
            row=db.execute("SELECT delivery_note_id FROM packages WHERE id=?",(package_id,)).fetchone()
            db.execute("UPDATE delivery_notes SET received_at=COALESCE(received_at,datetime('now')) WHERE id=?",(row[0],))
            for line in db.execute("SELECT pl.replenishment_line_id,rl.product_id,pl.quantity,dn.destination_location_id FROM package_lines pl JOIN replenishment_lines rl ON rl.id=pl.replenishment_line_id JOIN packages p ON p.id=pl.package_id JOIN delivery_notes dn ON dn.id=p.delivery_note_id WHERE p.id=?",(package_id,)).fetchall():
                db.execute("INSERT INTO inventory_balances(product_id,location_id,pending_quantity) VALUES (?,?,?) ON CONFLICT(product_id,location_id) DO UPDATE SET pending_quantity=pending_quantity+excluded.pending_quantity",(line[1],line[3],line[2]))
            if not seal_intact:
                self._transition(db,package_id,PackageStatus.REJECTED,actor,"Rechazo por precinto violado")
                self._remove_pending(db,package_id)

    def verify_package(self, package_id: int, actor: str="Operador local"):
        with self._db() as db:
            row=db.execute("SELECT seal_check FROM packages WHERE id=?",(package_id,)).fetchone()
            if row is None or row[0] != "INTACTO": raise ValueError("El bulto recibido no tiene precinto intacto")
            self._transition(db,package_id,PackageStatus.VERIFIED,actor)
            for line in db.execute("SELECT rl.product_id,pl.quantity,dn.destination_location_id FROM package_lines pl JOIN replenishment_lines rl ON rl.id=pl.replenishment_line_id JOIN packages p ON p.id=pl.package_id JOIN delivery_notes dn ON dn.id=p.delivery_note_id WHERE p.id=?",(package_id,)).fetchall():
                db.execute("UPDATE inventory_balances SET pending_quantity=pending_quantity-?,available_quantity=available_quantity+? WHERE product_id=? AND location_id=?",(line[1],line[1],line[0],line[2]))
                db.execute("INSERT INTO inventory_movements(product_id,location_id,quantity,condition,operation_type,operation_id) VALUES (?,?,?,'DISPONIBLE','RECEPCION_VERIFICADA',?)",(line[0],line[2],line[1],package_id))

    def _remove_pending(self, db, package_id):
        for line in db.execute("SELECT rl.product_id,pl.quantity,dn.destination_location_id FROM package_lines pl JOIN replenishment_lines rl ON rl.id=pl.replenishment_line_id JOIN packages p ON p.id=pl.package_id JOIN delivery_notes dn ON dn.id=p.delivery_note_id WHERE p.id=?",(package_id,)).fetchall():
            db.execute("UPDATE inventory_balances SET pending_quantity=pending_quantity-? WHERE product_id=? AND location_id=?",(line[1],line[0],line[2]))

    def package_history(self, package_id: int) -> list[sqlite3.Row]:
        with self._db() as db: return list(db.execute("SELECT * FROM package_status_history WHERE package_id=? ORDER BY id",(package_id,)))

    def delivery_notes(self) -> list[sqlite3.Row]:
        with self._db() as db: return list(db.execute("SELECT * FROM delivery_notes ORDER BY id"))

    def replenishments(self):
        with self._db() as db:
            return list(db.execute("SELECT r.*,l.name destination FROM replenishments r JOIN locations l ON l.id=r.destination_location_id ORDER BY r.id DESC"))

    def replenishment_lines(self, replenishment_id):
        with self._db() as db:
            return list(db.execute("SELECT rl.*,p.code,p.name FROM replenishment_lines rl JOIN products p ON p.id=rl.product_id WHERE replenishment_id=?", (replenishment_id,)))

    def packages(self):
        with self._db() as db:
            return list(db.execute("SELECT p.*,dn.number delivery_note,dn.destination_location_id FROM packages p JOIN delivery_notes dn ON dn.id=p.delivery_note_id ORDER BY p.id DESC"))

    def package_lines(self, package_id):
        with self._db() as db:
            return list(db.execute("SELECT pl.*,rl.product_id,pr.code,pr.name FROM package_lines pl JOIN replenishment_lines rl ON rl.id=pl.replenishment_line_id JOIN products pr ON pr.id=rl.product_id WHERE pl.package_id=?", (package_id,)))
