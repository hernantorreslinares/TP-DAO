"""Servicios transaccionales para ventas, cobros, comprobantes y devoluciones."""

from dataclasses import asdict
from datetime import date
from uuid import uuid4
from .dao import SalesDAO
from .database import connect
from .domain import PaymentInput

VALID_METHODS = {"EFECTIVO", "DEBITO", "CREDITO", "TRANSFERENCIA", "OTRO"}


class SalesService:
    def __init__(self, database_path=None):
        self.database_path = database_path

    def _db(self):
        return connect(self.database_path)

    def register_sale(self, location_id: int, lines, payments, receipt_number: str | None = None,
                      receipt_failure_hook=None) -> int:
        lines = list(lines)
        payments = list(payments)
        if not lines or not payments:
            raise ValueError("La venta requiere productos y al menos un pago")
        if len({line.product_id for line in lines}) != len(lines):
            raise ValueError("No repita productos; consolide sus cantidades")
        if any(type(line.quantity) is not int or line.quantity <= 0 for line in lines):
            raise ValueError("Las cantidades deben ser positivas")
        if any(type(p.amount_cents) is not int or p.amount_cents <= 0 or p.method not in VALID_METHODS for p in payments):
            raise ValueError("Pago inválido")
        receipt_number = receipt_number or f"T-{uuid4().hex.upper()}"
        with self._db() as db:
            loc = db.execute("SELECT location_type,active FROM locations WHERE id=?", (location_id,)).fetchone()
            if loc is None or loc[0] != "LOCAL" or not loc[1]:
                raise ValueError("La venta debe registrarse en un local activo")
            details=[]; total=0
            for line in lines:
                product=db.execute("SELECT price_cents,reference_cost_cents,active FROM products WHERE id=?",(line.product_id,)).fetchone()
                balance=db.execute("SELECT available_quantity FROM inventory_balances WHERE product_id=? AND location_id=?",(line.product_id,location_id)).fetchone()
                if product is None or not product[2]: raise ValueError(f"Producto {line.product_id} inexistente o inactivo")
                available=balance[0] if balance else 0
                if line.quantity > available: raise ValueError(f"Stock insuficiente para producto {line.product_id}")
                total += line.quantity * product[0]
                details.append((line,product[0],product[1]))
            paid=sum(p.amount_cents for p in payments)
            if paid < total:
                raise ValueError("Importe Insuficiente")
            change=paid-total
            if change > sum(p.amount_cents for p in payments if p.method=='EFECTIVO'):
                raise ValueError("Los pagos electrónicos no pueden superar el total de la venta")
            collected=[]
            for p in reversed(payments):
                deduction=min(change,p.amount_cents) if p.method=='EFECTIVO' else 0
                change-=deduction
                if p.amount_cents>deduction:
                    collected.append(PaymentInput(p.method,p.amount_cents-deduction,p.reference))
            payments=list(reversed(collected))
            sale_id=db.execute("INSERT INTO sales(location_id,total_cents) VALUES (?,?)",(location_id,total)).lastrowid
            for line,price,cost in details:
                sale_line_id=db.execute("INSERT INTO sale_lines(sale_id,product_id,quantity,unit_price_cents,unit_cost_cents) VALUES (?,?,?,?,?)",(sale_id,line.product_id,line.quantity,price,cost)).lastrowid
                db.execute("UPDATE inventory_balances SET available_quantity=available_quantity-? WHERE product_id=? AND location_id=?",(line.quantity,line.product_id,location_id))
                db.execute("INSERT INTO inventory_movements(product_id,location_id,quantity,condition,operation_type,operation_id,note) VALUES (?,?,?,'DISPONIBLE','VENTA',?,?)",(line.product_id,location_id,line.quantity,sale_id,f"detalle={sale_line_id}; salida"))
            for payment in payments:
                db.execute("INSERT INTO payments(sale_id,method,amount_cents,reference) VALUES (?,?,?,?)",(sale_id,payment.method,payment.amount_cents,payment.reference))
                db.execute("INSERT INTO cash_movements(location_id,movement_type,method,amount_cents,sale_id) VALUES (?,'COBRO',?,?,?)",(location_id,payment.method,payment.amount_cents,sale_id))
            if receipt_failure_hook:
                receipt_failure_hook(db, sale_id)
            db.execute("INSERT INTO receipts(sale_id,number) VALUES (?,?)",(sale_id,receipt_number))
            return sale_id

    def refund_sale(self, sale_id: int, lines, method: str, reason: str = "") -> int:
        lines=list(lines)
        if not lines or method not in VALID_METHODS:
            raise ValueError("La devolución requiere detalles y un medio de reintegro válido")
        if any(type(line.quantity) is not int or line.quantity <= 0 or line.condition not in ("VENDIBLE","DANADO") for line in lines):
            raise ValueError("Detalle de devolución inválido")
        with self._db() as db:
            sale=db.execute("SELECT location_id FROM sales WHERE id=?",(sale_id,)).fetchone()
            if sale is None: raise ValueError("Venta inexistente")
            location_id=sale[0]; details=[]; total=0
            quantities_by_line = {}
            for line in lines:
                quantities_by_line[line.sale_line_id] = quantities_by_line.get(line.sale_line_id, 0) + line.quantity
            for sale_line_id, requested_quantity in quantities_by_line.items():
                original=db.execute("SELECT product_id,quantity,unit_price_cents FROM sale_lines WHERE id=? AND sale_id=?",(sale_line_id,sale_id)).fetchone()
                if original is None: raise ValueError("El renglón no pertenece a la venta")
                refunded=db.execute("SELECT COALESCE(SUM(rl.quantity),0) FROM refund_lines rl JOIN refunds r ON r.id=rl.refund_id WHERE r.sale_id=? AND rl.sale_line_id=?",(sale_id,sale_line_id)).fetchone()[0]
                if requested_quantity > original[1]-refunded: raise ValueError("La cantidad supera lo todavía devolvible")
            for line in lines:
                original=db.execute("SELECT product_id,quantity,unit_price_cents FROM sale_lines WHERE id=? AND sale_id=?",(line.sale_line_id,sale_id)).fetchone()
                value=line.quantity*original[2]
                details.append((line,original[0],value)); total+=value
            captured=db.execute("SELECT COALESCE(SUM(amount_cents),0) FROM payments WHERE sale_id=?",(sale_id,)).fetchone()[0]
            past=db.execute("SELECT COALESCE(SUM(total_cents),0) FROM refunds WHERE sale_id=?",(sale_id,)).fetchone()[0]
            if total > captured-past: raise ValueError("El reintegro supera el importe cobrado pendiente")
            refund_id=db.execute("INSERT INTO refunds(sale_id,reason,total_cents) VALUES (?,?,?)",(sale_id,reason.strip(),total)).lastrowid
            db.execute("INSERT INTO cash_movements(location_id,movement_type,method,amount_cents,refund_id) VALUES (?,'REINTEGRO',?,?,?)",(location_id,method,total,refund_id))
            for line,product_id,value in details:
                db.execute("INSERT INTO refund_lines(refund_id,sale_line_id,quantity,amount_cents,condition) VALUES (?,?,?,?,?)",(refund_id,line.sale_line_id,line.quantity,value,line.condition))
                if line.condition == "VENDIBLE":
                    db.execute("INSERT INTO inventory_balances(product_id,location_id,available_quantity,pending_quantity) VALUES (?,?,?,0) ON CONFLICT(product_id,location_id) DO UPDATE SET available_quantity=available_quantity+excluded.available_quantity",(product_id,location_id,line.quantity))
                    condition="DISPONIBLE"; note="devolución vendible"
                else:
                    condition="MERMA"; note="devolución dañada/no vendible"
                db.execute("INSERT INTO inventory_movements(product_id,location_id,quantity,condition,operation_type,operation_id,note) VALUES (?,?,?,?,?,?,?)",(product_id,location_id,line.quantity,condition,"DEVOLUCION",refund_id,note))
            return refund_id

    def sales(self):
        with self._db() as db:
            return list(db.execute("SELECT s.*,l.name location,r.number receipt_number FROM sales s JOIN locations l ON l.id=s.location_id JOIN receipts r ON r.sale_id=s.id ORDER BY s.id DESC"))

    def sale_lines(self, sale_id: int):
        with self._db() as db:
            return list(db.execute("SELECT sl.*,p.code,p.name FROM sale_lines sl JOIN products p ON p.id=sl.product_id WHERE sl.sale_id=? ORDER BY sl.id",(sale_id,)))

    def refund_history(self, start_date: str | None = None, end_date: str | None = None,
                       sale_query: str = ""):
        for value in (start_date, end_date):
            if value:
                try:
                    date.fromisoformat(value)
                except ValueError as exc:
                    raise ValueError("Las fechas deben tener formato AAAA-MM-DD") from exc
        if start_date and end_date and start_date > end_date:
            raise ValueError("La fecha inicial no puede ser posterior a la final")
        with self._db() as db:
            return SalesDAO(db).refund_history(start_date, end_date, sale_query.strip())

    def refund_details(self, refund_id: int):
        with self._db() as db:
            return SalesDAO(db).refund_details(refund_id)
