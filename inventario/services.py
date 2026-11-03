"""Casos de uso de catálogo y logística, independientes de la interfaz."""

from datetime import datetime
import sqlite3
from typing import Iterable

from .database import connect
from .domain import PackageStatus, state_for
from .identifiers import normalize_tax_id


def _positive_integer(value, label="Cantidad"):
    if type(value) is not int or value <= 0:
        raise ValueError(f"{label} debe ser un entero positivo")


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

    def create_location(self, name: str, location_type: str, description: str = "", active: bool = True) -> int:
        if location_type not in ("CD", "LOCAL"):
            raise ValueError("Tipo de ubicación inválido")
        name = _required(name, "Nombre")
        with self._db() as db:
            cur = db.execute("INSERT INTO locations(name,location_type,description,active) VALUES (?,?,?,?)",
                             (name, location_type, description.strip(), int(active)))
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
        with self._db() as db: return list(db.execute("SELECT * FROM categories ORDER BY id"))

    def create_supplier(self, tax_id: str, name: str, contact: str = "", active: bool = True) -> int:
        with self._db() as db:
            return db.execute("INSERT INTO suppliers(tax_id,name,contact,active) VALUES (?,?,?,?)",
                              (normalize_tax_id(tax_id), _required(name, "Razón social"), contact.strip(), int(active))).lastrowid

    def update_supplier(self, supplier_id: int, tax_id: str, name: str, contact: str = "", active: bool = True) -> None:
        with self._db() as db:
            cur = db.execute("UPDATE suppliers SET tax_id=?,name=?,contact=?,active=? WHERE id=?",
                             (normalize_tax_id(tax_id), _required(name, "Razón social"), contact.strip(), int(active), supplier_id))
            if not cur.rowcount: raise ValueError("Proveedor inexistente")

    def suppliers(self) -> list[sqlite3.Row]:
        with self._db() as db: return list(db.execute("SELECT * FROM suppliers ORDER BY id"))

    def create_product(self, code: str, name: str, category_id: int, price_cents: int,
                       reference_cost_cents: int, minimum_stock: int, supplier_ids: Iterable[int] = (), active: bool = True) -> int:
        self._validate_amounts(price_cents, reference_cost_cents, minimum_stock)
        with self._db() as db:
            cur = db.execute("""INSERT INTO products(code,name,category_id,price_cents,reference_cost_cents,minimum_stock,active)
                VALUES (?,?,?,?,?,?,?)""", (_required(code, "Código"), _required(name, "Nombre"), category_id,
                                         price_cents, reference_cost_cents, minimum_stock, int(active)))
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
        if any(type(v) is not int or v < 0 for v in values): raise ValueError("Precios, costos y mínimo deben ser enteros no negativos")

    def products(self) -> list[sqlite3.Row]:
        with self._db() as db: return list(db.execute("SELECT p.*,c.name category_name FROM products p JOIN categories c ON c.id=p.category_id ORDER BY p.id"))

    def find_supplier(self, term: str):
        from .identifiers import normalize_tax_id
        term=(term or '').strip()
        with self._db() as db:
            if not term: return []
            digits=''.join(c for c in term if c.isdigit())
            return list(db.execute("""SELECT * FROM suppliers WHERE
                instr(lower(name),lower(?))>0 OR CAST(id AS TEXT)=? OR
                (?<>'' AND instr(replace(replace(tax_id,'-',''),'.',''),?)>0)
                ORDER BY id""",(term,term,digits,digits)))

    def resolve_supplier_cuits(self, values):
        from .identifiers import normalize_tax_id
        identifiers=[normalize_tax_id(v) for v in values]
        if len(identifiers)!=len(set(identifiers)):
            raise ValueError('Proveedor repetido')
        with self._db() as db:
            result=[]
            for identifier in identifiers:
                row=db.execute("SELECT id FROM suppliers WHERE tax_id=?",(identifier,)).fetchone()
                if row is None: raise ValueError('No se encontró proveedor')
                result.append(row[0])
            return result

    def operational_stock(self, product_id=None, location_id=None):
        sql="""SELECT l.id location_id,l.name location,p.id product_id,p.code,p.name product,
            coalesce(b.available_quantity,0) available_quantity,coalesce(b.pending_quantity,0) pending_quantity,
            p.minimum_stock,CASE WHEN coalesce(b.available_quantity,0)<=p.minimum_stock THEN 1 ELSE 0 END at_minimum
            FROM locations l CROSS JOIN products p LEFT JOIN inventory_balances b
            ON b.location_id=l.id AND b.product_id=p.id WHERE l.location_type='LOCAL' AND l.active=1 AND p.active=1"""
        args=[]
        if product_id is not None: sql+=' AND p.id=?';args.append(product_id)
        if location_id is not None: sql+=' AND l.id=?';args.append(location_id)
        with self._db() as db: return list(db.execute(sql+' ORDER BY l.id,p.id',args))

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

    def create_replenishment(self, destination_location_id: int, lines: Iterable[tuple[int, int]], *, expected_stock=None) -> int:
        lines = list(lines)
        if not lines or any(type(qty) is not int or qty <= 0 for _, qty in lines) or len({pid for pid,_ in lines}) != len(lines):
            raise ValueError("La reposición requiere productos únicos y cantidades positivas")
        with self._db() as db:
            if expected_stock is not None:
                from .dashboard_dao import DashboardDAO
                from .dashboard_service import DashboardService
                db.execute("BEGIN IMMEDIATE")
                current=DashboardService.stock_token(DashboardDAO(db).inventory(destination_location_id))
                if any(pid not in current or pid not in expected_stock or current[pid]!=expected_stock[pid] for pid,_ in lines):
                    raise ValueError("Cambió el stock, el mínimo o lo pendiente. Actualizá y revisá la sugerencia antes de confirmar.")
            dc = db.execute("SELECT id FROM locations WHERE location_type='CD'").fetchone()
            dest = db.execute("SELECT location_type FROM locations WHERE id=? AND active=1", (destination_location_id,)).fetchone()
            if dc is None or dest is None or dest[0] != "LOCAL": raise ValueError("Debe existir un CD y el destino debe ser un local activo")
            cur = db.execute("INSERT INTO replenishments(origin_location_id,destination_location_id) VALUES (?,?)", (dc[0],destination_location_id))
            rid=cur.lastrowid
            db.executemany("INSERT INTO replenishment_lines(replenishment_id,product_id,requested_quantity) VALUES (?,?,?)",[(rid,p,q) for p,q in lines])
            return rid

    def create_delivery_note(self, replenishment_id: int, number: str) -> int:
        with self._db() as db:
            number=_required(number,'Número de remito')
            if db.execute('SELECT 1 FROM delivery_notes WHERE number=?',(number,)).fetchone():
                raise ValueError('El número de remito ya existe')
            order=db.execute("SELECT origin_location_id,destination_location_id,status FROM replenishments WHERE id=?",(replenishment_id,)).fetchone()
            if order is None: raise ValueError("Reposición inexistente")
            if order[2] in ('CERRADA','CANCELADA'): raise ValueError("La reposición está cerrada")
            note_id=db.execute("INSERT INTO delivery_notes(number,replenishment_id,origin_location_id,destination_location_id) VALUES (?,?,?,?)",
                              (_required(number,"Número de remito"),replenishment_id,order[0],order[1])).lastrowid
            self._refresh_order(db,replenishment_id)
            return note_id

    def create_package(self, delivery_note_id: int, identifier: str) -> int:
        with self._db() as db:
            identifier=_required(identifier,'Identificador de bulto')
            if db.execute('SELECT 1 FROM packages WHERE identifier=?',(identifier,)).fetchone():
                raise ValueError('El identificador del bulto ya existe')
            package_id=db.execute("INSERT INTO packages(delivery_note_id,identifier) VALUES (?,?)",(delivery_note_id,_required(identifier,"Identificador de bulto"))).lastrowid
            self._refresh_order_for_package(db,package_id)
            return package_id

    def add_package_line(self, package_id: int, replenishment_line_id: int, quantity: int) -> None:
        _positive_integer(quantity)
        with self._db() as db:
            row=db.execute("""SELECT p.status, dn.replenishment_id, rl.replenishment_id
                FROM packages p JOIN delivery_notes dn ON dn.id=p.delivery_note_id
                JOIN replenishment_lines rl ON rl.id=? WHERE p.id=?""", (replenishment_line_id,package_id)).fetchone()
            if row is None or row[0]!='Preparado' or row[1]!=row[2]:
                raise ValueError("El bulto debe estar Preparado y la línea pertenecer a su reposición")
            db.execute("""INSERT INTO package_lines(package_id,replenishment_line_id,quantity)
                VALUES (?,?,?) ON CONFLICT(package_id,replenishment_line_id)
                DO UPDATE SET quantity=package_lines.quantity+excluded.quantity""",
                (package_id,replenishment_line_id,quantity))
            self._refresh_order_for_package(db,package_id)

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
            if not db.execute("SELECT 1 FROM package_lines WHERE package_id=?",(package_id,)).fetchone():
                raise ValueError("No se puede precintar un bulto vacío")
            db.execute("UPDATE packages SET seal_code=?,sealed_at=datetime('now') WHERE id=?",(_required(seal_code,"Precinto"),package_id))
            self._transition(db,package_id,PackageStatus.SEALED,actor)

    def dispatch_package(self, package_id: int, actor: str="Operador local"):
        with self._db() as db:
            unsealed=db.execute("""SELECT 1 FROM packages sibling JOIN packages current
                ON sibling.delivery_note_id=current.delivery_note_id
                WHERE current.id=? AND sibling.status='Preparado' LIMIT 1""",(package_id,)).fetchone()
            if unsealed: raise ValueError("Precintá todos los bultos del remito antes del primer despacho")
            db.execute("UPDATE packages SET dispatched_at=datetime('now') WHERE id=?",(package_id,))
            self._transition(db,package_id,PackageStatus.IN_TRANSIT,actor)
            db.execute("""UPDATE delivery_notes SET dispatched_at=COALESCE(dispatched_at,datetime('now'))
                WHERE id=(SELECT delivery_note_id FROM packages WHERE id=?)""",(package_id,))
            self._refresh_order_for_package(db,package_id)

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
                db.execute("""UPDATE delivery_notes SET document_status='Rechazado',
                    document_verified_at=datetime('now') WHERE id=? AND document_status='Pendiente'
                    AND NOT EXISTS (SELECT 1 FROM packages WHERE delivery_note_id=? AND status<>'Rechazado')""",(row[0],row[0]))
                self._refresh_order_for_package(db,package_id)

    def verify_package(self, package_id: int, actor: str="Operador local"):
        with self._db() as db:
            row=db.execute("SELECT seal_check,status,delivery_note_id FROM packages WHERE id=?",(package_id,)).fetchone()
            if row is None or row[0] != "INTACTO": raise ValueError("El bulto recibido no tiene precinto intacto")
            if row[1]=='Verificado':
                if not self._unreleased_package_lines(db,package_id):
                    raise ValueError("El bulto ya fue verificado y su stock está disponible")
            else:
                self._transition(db,package_id,PackageStatus.VERIFIED,actor)
            note=db.execute("SELECT document_status FROM delivery_notes WHERE id=?",(row[2],)).fetchone()
            if note[0]=='Rechazado': raise ValueError("El remito está rechazado")
            db.execute("""UPDATE delivery_notes SET document_status='Verificado',
                document_verified_at=COALESCE(document_verified_at,datetime('now'))
                WHERE id=? AND document_status='Pendiente'""",(row[2],))
            self._release_package_stock(db,package_id)
            self._refresh_order_for_package(db,package_id)

    def _unreleased_package_lines(self, db, package_id):
        return db.execute("""SELECT rl.product_id,pl.quantity,dn.destination_location_id
            FROM package_lines pl JOIN replenishment_lines rl ON rl.id=pl.replenishment_line_id
            JOIN packages p ON p.id=pl.package_id JOIN delivery_notes dn ON dn.id=p.delivery_note_id
            WHERE p.id=? AND NOT EXISTS (SELECT 1 FROM inventory_movements im
                WHERE im.operation_type='RECEPCION_VERIFICADA' AND im.operation_id=p.id
                AND im.product_id=rl.product_id)""",(package_id,)).fetchall()

    def package_requires_release(self, package_id):
        """Compatibilidad con bultos verificados antes del flujo de un solo paso."""
        with self._db() as db:
            row=db.execute("SELECT status,seal_check FROM packages WHERE id=?",(package_id,)).fetchone()
            return bool(row and row[0]=='Verificado' and row[1]=='INTACTO'
                        and self._unreleased_package_lines(db,package_id))

    def _release_package_stock(self, db, package_id):
        for product,quantity,destination in self._unreleased_package_lines(db,package_id):
            cur=db.execute("""UPDATE inventory_balances SET pending_quantity=pending_quantity-?,
                available_quantity=available_quantity+? WHERE product_id=? AND location_id=? AND pending_quantity>=?""",
                (quantity,quantity,product,destination,quantity))
            if cur.rowcount!=1: raise ValueError("Saldo pendiente insuficiente para verificar el bulto")
            db.execute("""INSERT INTO inventory_movements(product_id,location_id,quantity,condition,operation_type,operation_id)
                VALUES (?,?,?,'DISPONIBLE','RECEPCION_VERIFICADA',?)""",(product,destination,quantity,package_id))

    def verify_delivery_note(self, delivery_note_id: int, actor: str="Operador local"):
        """Compatibilidad con integraciones previas; la UI verifica desde el bulto."""
        with self._db() as db:
            note=db.execute("SELECT document_status FROM delivery_notes WHERE id=?",(delivery_note_id,)).fetchone()
            if note is None: raise ValueError("Remito inexistente")
            if note[0]!='Pendiente': return
            packages=db.execute("SELECT id,status FROM packages WHERE delivery_note_id=?",(delivery_note_id,)).fetchall()
            if not packages or any(p[1] not in ('Verificado','Rechazado') for p in packages):
                raise ValueError("Todos los bultos deben estar verificados o rechazados")
            if not any(p[1]=='Verificado' for p in packages):
                db.execute("UPDATE delivery_notes SET document_status='Rechazado',document_verified_at=datetime('now') WHERE id=?",(delivery_note_id,))
                self._refresh_order(db,db.execute("SELECT replenishment_id FROM delivery_notes WHERE id=?",(delivery_note_id,)).fetchone()[0])
                return
            db.execute("UPDATE delivery_notes SET document_status='Verificado',document_verified_at=datetime('now') WHERE id=?",(delivery_note_id,))
            for package in packages:
                if package[1]!='Verificado': continue
                self._release_package_stock(db,package[0])
            self._refresh_order(db,db.execute("SELECT replenishment_id FROM delivery_notes WHERE id=?",(delivery_note_id,)).fetchone()[0])

    def _refresh_order_for_package(self,db,package_id):
        row=db.execute("""SELECT dn.replenishment_id FROM packages p JOIN delivery_notes dn ON dn.id=p.delivery_note_id WHERE p.id=?""",(package_id,)).fetchone()
        self._refresh_order(db,row[0])

    def _refresh_order(self,db,replenishment_id):
        row=db.execute("""SELECT
          (SELECT COALESCE(SUM(requested_quantity),0) FROM replenishment_lines WHERE replenishment_id=?) requested,
          (SELECT COALESCE(SUM(im.quantity),0) FROM inventory_movements im JOIN packages p ON p.id=im.operation_id
           JOIN delivery_notes dn ON dn.id=p.delivery_note_id WHERE dn.replenishment_id=? AND im.operation_type='RECEPCION_VERIFICADA') released,
          (SELECT COUNT(*) FROM packages p JOIN delivery_notes dn ON dn.id=p.delivery_note_id WHERE dn.replenishment_id=? AND p.status IN ('En tránsito','Recibido','Verificado','Rechazado')) progressed,
          (SELECT COUNT(*) FROM delivery_notes WHERE replenishment_id=?) packed""",
          (replenishment_id,)*4).fetchone()
        status='CERRADA' if row[1]>=row[0] else 'DESPACHADA' if row[2] else 'PREPARANDO' if row[3] else 'BORRADOR'
        db.execute("UPDATE replenishments SET status=? WHERE id=? AND status<>'CANCELADA'",(status,replenishment_id))

    def _remove_pending(self, db, package_id):
        for line in db.execute("SELECT rl.product_id,pl.quantity,dn.destination_location_id FROM package_lines pl JOIN replenishment_lines rl ON rl.id=pl.replenishment_line_id JOIN packages p ON p.id=pl.package_id JOIN delivery_notes dn ON dn.id=p.delivery_note_id WHERE p.id=?",(package_id,)).fetchall():
            db.execute("UPDATE inventory_balances SET pending_quantity=pending_quantity-? WHERE product_id=? AND location_id=?",(line[1],line[0],line[2]))

    def package_history(self, package_id: int) -> list[sqlite3.Row]:
        with self._db() as db: return list(db.execute("SELECT * FROM package_status_history WHERE package_id=? ORDER BY id",(package_id,)))

    def delivery_notes(self) -> list[sqlite3.Row]:
        with self._db() as db: return list(db.execute("""SELECT dn.*,origin.name origin_name,dest.name destination_name
            FROM delivery_notes dn JOIN locations origin ON origin.id=dn.origin_location_id
            JOIN locations dest ON dest.id=dn.destination_location_id ORDER BY dn.id"""))

    def replenishments(self):
        with self._db() as db:
            return list(db.execute("SELECT r.*,l.name destination FROM replenishments r JOIN locations l ON l.id=r.destination_location_id ORDER BY r.id DESC"))

    def replenishment_lines(self, replenishment_id):
        with self._db() as db:
            return list(db.execute("""SELECT rl.*,p.code,p.name,
                COALESCE((SELECT SUM(pl.quantity) FROM package_lines pl JOIN packages b ON b.id=pl.package_id
                  WHERE pl.replenishment_line_id=rl.id AND b.status='Verificado'),0) verified_quantity,
                COALESCE((SELECT SUM(pl.quantity) FROM package_lines pl JOIN packages b ON b.id=pl.package_id
                  WHERE pl.replenishment_line_id=rl.id AND b.status='Rechazado'),0) rejected_quantity,
                COALESCE((SELECT SUM(im.quantity) FROM inventory_movements im JOIN packages b ON b.id=im.operation_id
                  JOIN package_lines pl ON pl.package_id=b.id WHERE pl.replenishment_line_id=rl.id
                    AND im.product_id=rl.product_id AND im.operation_type='RECEPCION_VERIFICADA'),0) released_quantity
                FROM replenishment_lines rl JOIN products p ON p.id=rl.product_id
                WHERE rl.replenishment_id=? ORDER BY rl.id""", (replenishment_id,)))

    def packages(self):
        with self._db() as db:
            return list(db.execute("SELECT p.*,dn.number delivery_note,dn.destination_location_id FROM packages p JOIN delivery_notes dn ON dn.id=p.delivery_note_id ORDER BY p.id DESC"))

    def package_lines(self, package_id):
        with self._db() as db:
            return list(db.execute("SELECT pl.*,rl.product_id,pr.code,pr.name FROM package_lines pl JOIN replenishment_lines rl ON rl.id=pl.replenishment_line_id JOIN products pr ON pr.id=rl.product_id WHERE pl.package_id=?", (package_id,)))
