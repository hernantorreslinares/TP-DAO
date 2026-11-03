"""Genera una base comercial simulada, aislada de inventario.sqlite3.

Uso: python scripts/seed_comercial.py
Nunca agrega datos a una base existente ni reemplaza una demostración anterior.
"""

import argparse
import csv
import gc
import os
import random
import sqlite3
import sys
import tempfile
from contextlib import closing
from datetime import datetime, time, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from scripts.demo_catalog import products  # noqa: E402
from inventario.database import (  # noqa: E402
    connect, default_database_path, demonstration_time, initialize_database,
)
from inventario.date_format import ARGENTINA, business_today  # noqa: E402
from inventario.domain import PaymentInput, RefundLineInput, SaleLineInput  # noqa: E402
from inventario.sales_service import SalesService  # noqa: E402
from inventario.services import InventoryService  # noqa: E402
from inventario.dashboard_service import DashboardService  # noqa: E402
from inventario.reporting import ReportService  # noqa: E402


SEED = 20261103
STORES = (
    "Sucursal Centro", "Sucursal Nueva Córdoba", "Sucursal General Paz",
    "Sucursal Alta Córdoba", "Sucursal Cerro de las Rosas",
)
SUPPLIERS = (
    "Distribuidora serrana de almacén", "Mayorista de granos Córdoba",
    "Abastecedora de bebidas Córdoba", "Distribución regional de gaseosas",
    "Mayorista lácteo centro", "Distribución de refrigerados",
    "Abastecedora de limpieza", "Mayorista de artículos del hogar",
    "Distribución de perfumería", "Mayorista de higiene",
    "Distribuidora de golosinas", "Mayorista de snacks",
    "Abastecedora de conservas", "Mayorista de pastas y harinas",
    "Distribución de desayuno y condimentos",
)
CATEGORY_SUPPLIERS = {
    "Almacén": (0, 1), "Bebidas sin alcohol": (2, 3),
    "Lácteos": (4, 5), "Limpieza": (6, 7),
    "Higiene personal": (8, 9), "Galletitas y snacks": (10, 11),
    "Conservas": (12, 0), "Pastas y harinas": (13, 1),
    "Aceites y condimentos": (14, 0), "Desayuno": (14, 4),
}
# Costo estimado como proporción del precio minorista, variable por rubro.
COST_RATIOS = (0.76, 0.72, 0.81, 0.68, 0.71, 0.66, 0.74, 0.77, 0.80, 0.69)


def at(day, hour=12, minute=0):
    local = datetime.combine(day, time(hour, minute), ARGENTINA)
    return local.astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


def run_at(day, hour, minute, operation):
    with demonstration_time(at(day, hour, minute)):
        return operation()


def seed_catalog(inventory, today):
    catalog = products()
    category_names = list(dict.fromkeys(p.category for p in catalog))
    cd = run_at(today-timedelta(days=96), 8, 0,
                lambda: inventory.create_location("Centro de Distribución", "CD",
                                                  "Origen documental; existencias no administradas"))
    stores = [run_at(today-timedelta(days=96), 8, i+1,
                     lambda name=name: inventory.create_location(name, "LOCAL", "Córdoba, Argentina · datos simulados"))
              for i, name in enumerate(STORES)]
    categories = {name: inventory.create_category(name) for name in category_names}
    suppliers = [inventory.create_supplier(f"SIMCUIT{i+1:04d}", name,
                                           "Identificador no fiscal de demostración")
                 for i, name in enumerate(SUPPLIERS)]
    ids = []
    prices = {}
    for i, item in enumerate(catalog):
        category_index = category_names.index(item.category)
        cost = round(item.price_pesos*100*COST_RATIOS[category_index])
        # Los 20 productos más rotativos comienzan con un precio histórico
        # estimado; a mitad del período se actualizará el precio del catálogo.
        price = round(item.price_pesos*100*(0.95 if i < 20 else 1))
        minimum = 12 if i < 30 else 8 if i < 70 else 5
        if i % 10 == 9:
            minimum = 7  # Algunos quedarán sin stock para probar alertas.
        sid = [suppliers[j] for j in CATEGORY_SUPPLIERS[item.category]]
        product_id = inventory.create_product(f"SIM-{i+1:03d}", item.name,
                                              categories[item.category], price, cost,
                                              minimum, sid)
        ids.append(product_id)
        prices[product_id] = (price, cost, item.price_pesos*100)
    return cd, stores, ids, prices


def initial_stock(inventory, stores, ids, today):
    """Veinte órdenes verificadas abastecen los locales antes de vender."""
    count = 0
    for branch, store_id in enumerate(stores):
        for group in range(4):
            day = today-timedelta(days=95-branch)
            chosen = [(i, ids[i]) for i in range(group*25, (group+1)*25)
                      if i % 10 != 9]
            quantities = [(pid, 35 if i < 30 else 15 if i < 70 else 9)
                          for i, pid in chosen]
            rid = run_at(day, 9, group*4,
                         lambda: inventory.create_replenishment(store_id, quantities))
            note = run_at(day, 9, group*4+1,
                          lambda: inventory.create_delivery_note(rid, f"SIM-REM-IN-{branch+1:02d}-{group+1:02d}"))
            lines = inventory.replenishment_lines(rid)
            packages = []
            for half in range(2):
                number = f"SIM-BUL-IN-{branch+1:02d}-{group+1:02d}-{half+1}"
                package = run_at(day, 10, half*3,
                                 lambda number=number: inventory.create_package(note, number))
                for line in lines[half::2]:
                    inventory.add_package_line(package, line["id"], line["requested_quantity"])
                packages.append(package)
            for half, package in enumerate(packages):
                run_at(day, 11, half, lambda package=package: inventory.seal_package(package, f"SIM-PREC-IN-{branch+1:02d}-{group+1:02d}-{half+1}", "Carga simulada"))
            for half, package in enumerate(packages):
                run_at(day, 13, half, lambda package=package: inventory.dispatch_package(package, "Carga simulada"))
            received = day+timedelta(days=1)
            for half, package in enumerate(packages):
                run_at(received, 10, half, lambda package=package: inventory.receive_package(package, True, "Carga simulada"))
                run_at(received, 11, half, lambda package=package: inventory.verify_package(package, "Carga simulada"))
            count += 1
    return count


def later_order(inventory, stores, ids, today, index):
    """Órdenes recientes con etapas distintas y faltantes reales."""
    day = today-timedelta(days=20-index)
    store = stores[index % len(stores)]
    chosen = [ids[(index*7+j*9) % 90] for j in range(4)]
    chosen = list(dict.fromkeys(chosen))
    lines = [(pid, 8+((index+j*3) % 9)) for j, pid in enumerate(chosen)]
    rid = run_at(day, 9, 0, lambda: inventory.create_replenishment(store, lines))
    kind = index % 10
    if kind == 0:
        return
    note = run_at(day, 9, 5, lambda: inventory.create_delivery_note(rid, f"SIM-REM-AD-{index+1:02d}"))
    if kind == 1:
        return
    order_lines = inventory.replenishment_lines(rid)
    package_count = 2 if kind == 7 else 1
    packages = []
    for part in range(package_count):
        package = run_at(day, 10, part,
                         lambda part=part: inventory.create_package(note, f"SIM-BUL-AD-{index+1:02d}-{part+1}"))
        selected = order_lines[part::2] if package_count == 2 else order_lines
        for line in selected:
            quantity = line["requested_quantity"]-(3 if kind == 8 else 0)
            inventory.add_package_line(package, line["id"], quantity)
        packages.append(package)
    if kind == 2:
        return
    for part, package in enumerate(packages):
        run_at(day, 11, part, lambda package=package, part=part:
               inventory.seal_package(package, f"SIM-PREC-AD-{index+1:02d}-{part+1}", "Carga simulada"))
    if kind == 3:
        return
    for part, package in enumerate(packages):
        run_at(day, 13, part, lambda package=package: inventory.dispatch_package(package, "Carga simulada"))
    if kind == 4:
        return
    received = day+timedelta(days=1)
    for part, package in enumerate(packages):
        if kind == 7 and part == 1:
            run_at(received, 10, part, lambda package=package: inventory.receive_package(package, False, "Carga simulada"))
        elif kind == 6:
            run_at(received, 10, part, lambda package=package: inventory.receive_package(package, False, "Carga simulada"))
        else:
            run_at(received, 10, part, lambda package=package: inventory.receive_package(package, True, "Carga simulada"))
            if kind in (7, 8, 9):
                run_at(received, 11, part, lambda package=package: inventory.verify_package(package, "Carga simulada"))


def sale_event(inventory, sales, stores, ids, prices, rng, day, serial):
    store = rng.choices(stores, weights=[5, 4, 3, 2, 2])[0]
    # Los más rotativos aparecen con mayor frecuencia, sin forzar compras
    # imposibles: la consulta lee solo unidades habilitadas por servicios.
    available = {r["product_id"]: r["available_quantity"] for r in inventory.stock(location_id=store)}
    candidates = [pid for i, pid in enumerate(ids) if available.get(pid, 0) > 0 and i % 10 != 9]
    if not candidates:
        raise RuntimeError("No queda stock para generar la venta simulada")
    count = min(rng.choices((1, 2, 3, 4), weights=(20, 40, 30, 10))[0], len(candidates))
    selected = []
    for _ in range(count):
        weights = [7 if ids.index(pid) < 30 else 3 if ids.index(pid) < 70 else 1 for pid in candidates]
        pid = rng.choices(candidates, weights=weights)[0]
        selected.append(pid)
        candidates.remove(pid)
    sale_lines = [SaleLineInput(pid, rng.randint(1, min(3, available[pid]))) for pid in selected]
    total = sum(line.quantity*prices[line.product_id][0] for line in sale_lines)
    methods = ("EFECTIVO", "DEBITO", "CREDITO", "TRANSFERENCIA")
    if serial % 7 == 0 and total >= 200:
        first = (total//2//100)*100
        payments = [PaymentInput("EFECTIVO", first), PaymentInput(rng.choice(methods[1:]), total-first)]
    else:
        payments = [PaymentInput(rng.choice(methods), total)]
    sale_id = sales.register_sale(store, sale_lines, payments,
                                  receipt_number=f"SIM-TICKET-{serial+1:05d}")
    return sale_id


def refund_event(sales, sale_id, rng, serial):
    lines = sales.sale_lines(sale_id)
    selected = rng.choice(lines)
    condition = "DANADO" if serial % 4 == 0 else "VENDIBLE"
    sales.refund_sale(sale_id, [RefundLineInput(selected["id"], 1, condition)],
                      ("EFECTIVO", "DEBITO", "TRANSFERENCIA")[serial % 3],
                      "Devolución simulada: " + ("envase dañado" if condition == "DANADO" else "cambio de producto"))


def operations(inventory, sales, stores, ids, prices, today):
    rng = random.Random(SEED)
    days = [today-timedelta(days=89-i) for i in range(90)]
    weighted = [2 if d.weekday() >= 5 else 1 for d in days]
    sale_days = sorted(rng.choices(days, weights=weighted, k=500))
    refund_serials = {round(index*470/21) for index in range(22)}
    order_days = {today-timedelta(days=20-i): i for i in range(20)}
    refund_queue = []
    refund_count = 0
    for day in days:
        if day in order_days:
            later_order(inventory, stores, ids, today, order_days[day])
        if day == today-timedelta(days=45):
            for pid in ids[:20]:
                current = next(p for p in inventory.products() if p["id"] == pid)
                _, cost, final_price = prices[pid]
                inventory.update_product(pid, current["code"], current["name"],
                                         current["category_id"], final_price, cost,
                                         current["minimum_stock"], True,
                                         inventory.product_supplier_ids(pid))
                prices[pid] = (final_price, cost, final_price)
        scheduled = [row for row in refund_queue if row[0] == day]
        for _, sale_id, serial in scheduled:
            run_at(day, 15, serial % 50, lambda sale_id=sale_id, serial=serial: refund_event(sales, sale_id, rng, serial))
            refund_count += 1
        for serial, sale_day in enumerate(sale_days):
            if sale_day != day:
                continue
            sale_id = run_at(day, 16+(serial % 5), serial % 60,
                             lambda serial=serial: sale_event(inventory, sales, stores, ids, prices, rng, day, serial))
            if serial in refund_serials and day < today:
                delay = min(2+serial % 7, (today-day).days)
                refund_queue.append((day+timedelta(days=delay), sale_id, serial))
        refund_queue = [row for row in refund_queue if row[0] != day]
    return refund_count


def validate(path, today):
    db = sqlite3.connect(path)
    db.row_factory = sqlite3.Row
    try:
        assert db.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        assert not db.execute("PRAGMA foreign_key_check").fetchall()
        for table, expected in (("locations", 6), ("categories", 10), ("products", 100),
                                ("suppliers", 15), ("replenishments", 40),
                                ("sales", 500), ("refunds", 22)):
            actual = db.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
            assert actual == expected, (table, actual, expected)
        assert not db.execute("SELECT 1 FROM inventory_balances WHERE available_quantity<0 OR pending_quantity<0").fetchone()
        assert not db.execute("SELECT 1 FROM sales s LEFT JOIN sale_lines sl ON sl.sale_id=s.id WHERE sl.id IS NULL").fetchone()
        assert not db.execute("SELECT 1 FROM refunds r LEFT JOIN sales s ON s.id=r.sale_id WHERE s.id IS NULL").fetchone()
        assert not db.execute("""SELECT 1 FROM sales s WHERE s.total_cents <> (
            SELECT SUM(sl.quantity*sl.unit_price_cents) FROM sale_lines sl WHERE sl.sale_id=s.id)
            OR s.total_cents <> (SELECT SUM(p.amount_cents) FROM payments p WHERE p.sale_id=s.id)""").fetchone()
        assert not db.execute("""SELECT 1 FROM cash_movements cm JOIN sales s ON s.id=cm.sale_id
            WHERE cm.movement_type='COBRO' AND NOT EXISTS (
              SELECT 1 FROM payments p WHERE p.sale_id=s.id AND p.method=cm.method AND p.amount_cents=cm.amount_cents)""").fetchone()
        assert not db.execute("""SELECT 1 FROM sales s WHERE EXISTS (
            SELECT method, SUM(amount_cents) amount FROM payments WHERE sale_id=s.id GROUP BY method
            EXCEPT SELECT method, SUM(amount_cents) amount FROM cash_movements
                   WHERE sale_id=s.id AND movement_type='COBRO' GROUP BY method) OR EXISTS (
            SELECT method, SUM(amount_cents) amount FROM cash_movements
                   WHERE sale_id=s.id AND movement_type='COBRO' GROUP BY method
            EXCEPT SELECT method, SUM(amount_cents) amount FROM payments WHERE sale_id=s.id GROUP BY method)""").fetchone()
        assert not db.execute("""SELECT 1 FROM refunds r WHERE r.total_cents <> (
            SELECT SUM(amount_cents) FROM refund_lines WHERE refund_id=r.id)
            OR r.total_cents <> (SELECT SUM(amount_cents) FROM cash_movements
                WHERE refund_id=r.id AND movement_type='REINTEGRO')""").fetchone()
        assert not db.execute("""SELECT 1 FROM replenishment_lines rl WHERE rl.allocated_quantity>
            rl.requested_quantity OR rl.allocated_quantity<0""").fetchone()
        assert not db.execute("""SELECT 1 FROM packages p WHERE p.status NOT IN
            ('Preparado','Precintado','En tránsito','Recibido','Verificado','Rechazado')""").fetchone()
        assert not db.execute("""SELECT 1 FROM package_status_history h WHERE h.status='Verificado'
            AND EXISTS (SELECT 1 FROM package_status_history prior WHERE prior.package_id=h.package_id
                AND prior.id<h.id AND prior.status='Rechazado')""").fetchone()
        assert not db.execute("""SELECT 1 FROM inventory_movements im JOIN packages p ON p.id=im.operation_id
            JOIN delivery_notes dn ON dn.id=p.delivery_note_id WHERE im.operation_type='RECEPCION_VERIFICADA'
            AND (p.status<>'Verificado' OR dn.document_status<>'Verificado')""").fetchone()
        assert not db.execute("""SELECT 1 FROM inventory_balances b WHERE b.available_quantity <> (
            COALESCE((SELECT SUM(quantity) FROM inventory_movements im
                WHERE im.product_id=b.product_id AND im.location_id=b.location_id
                AND im.operation_type='RECEPCION_VERIFICADA'),0)
            - COALESCE((SELECT SUM(quantity) FROM inventory_movements im
                WHERE im.product_id=b.product_id AND im.location_id=b.location_id
                AND im.operation_type='VENTA'),0)
            + COALESCE((SELECT SUM(quantity) FROM inventory_movements im
                WHERE im.product_id=b.product_id AND im.location_id=b.location_id
                AND im.operation_type='DEVOLUCION' AND im.condition='DISPONIBLE'),0))
            OR b.pending_quantity <> COALESCE((SELECT SUM(pl.quantity) FROM package_lines pl
                JOIN packages p ON p.id=pl.package_id JOIN delivery_notes dn ON dn.id=p.delivery_note_id
                JOIN replenishment_lines rl ON rl.id=pl.replenishment_line_id
                WHERE rl.product_id=b.product_id AND dn.destination_location_id=b.location_id
                  AND p.status='Recibido'),0)""").fetchone()
        assert not db.execute("""SELECT 1 FROM packages p WHERE p.prepared_at > COALESCE(p.sealed_at,p.prepared_at)
            OR (p.dispatched_at IS NOT NULL AND p.sealed_at > p.dispatched_at)
            OR (p.received_at IS NOT NULL AND p.dispatched_at > p.received_at)""").fetchone()
        assert not db.execute("""SELECT 1 FROM package_status_history h JOIN packages p ON p.id=h.package_id
            WHERE h.occurred_at < p.prepared_at""").fetchone()
        counts = {table: db.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
                  for table in ("locations","categories","suppliers","products","product_suppliers",
                                "replenishments","replenishment_lines","delivery_notes","packages",
                                "package_lines","package_status_history","inventory_balances",
                                "inventory_movements","sales","sale_lines","payments","receipts",
                                "cash_movements","refunds","refund_lines")}
    finally:
        db.close()
    start = (today-timedelta(days=29)).isoformat()
    end = today.isoformat()
    dashboard = DashboardService(path).snapshot(start, end)
    reports = ReportService(path)
    assert dashboard["totals"]["gross_sales_cents"] > 0
    assert reports.revenue(start, end) and reports.product_margin(start, end)
    assert reports.stock_levels() and reports.inventory_needs()
    assert reports.rejected_packages() and reports.logistics_performance(start, end)
    return counts


def write_prices(path):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8-sig") as stream:
        writer = csv.writer(stream)
        writer.writerow(("Código", "Producto", "Categoría", "Precio en pesos", "Tipo de precio", "Fuente", "Fecha de consulta", "Costo"))
        for i, item in enumerate(products(), 1):
            writer.writerow((f"SIM-{i:03d}", item.name, item.category, item.price_pesos,
                             "Observado" if item.observed else "Estimado para demostración",
                             item.source_url, "2026-11-03", "Estimado por categoría"))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path,
                        default=default_database_path().with_name("inventario_demo.sqlite3"))
    args = parser.parse_args()
    output = args.output.resolve()
    active = default_database_path().resolve()
    if output == active:
        parser.error("No se puede poblar la base activa")
    if output.exists():
        print(f"La base {output.name} ya existe; no se realizaron cambios ni se duplicaron registros")
        return
    output.parent.mkdir(parents=True, exist_ok=True)
    today = business_today()
    assert len(products()) == 100 and len(STORES) == 5 and len(SUPPLIERS) == 15
    if active.exists():
        existing = sorted(p for p in active.parent.glob(f"inventario_respaldo_pre_demo_{datetime.now():%Y%m%d}_*.sqlite3")
                          if p.stat().st_mtime >= active.stat().st_mtime)
        backup = existing[-1] if existing else active.with_name(f"inventario_respaldo_pre_demo_{datetime.now().strftime('%Y%m%d_%H%M%S')}.sqlite3")
        if not existing:
            with closing(sqlite3.connect(active)) as source, closing(sqlite3.connect(backup)) as target:
                source.backup(target)
        print("Respaldo de la base activa:", backup)
    descriptor, filename = tempfile.mkstemp(prefix="inventario_demo_", suffix=".sqlite3", dir=output.parent)
    os.close(descriptor)
    temporary = Path(filename)
    try:
        initialize_database(temporary)
        inventory = InventoryService(temporary)
        sales = SalesService(temporary)
        _, stores, ids, prices = seed_catalog(inventory, today)
        initial_stock(inventory, stores, ids, today)
        refunds = operations(inventory, sales, stores, ids, prices, today)
        if refunds != 22:
            raise AssertionError(f"Se esperaban 22 devoluciones; se generaron {refunds}")
        counts = validate(temporary, today)
        if output.exists():
            raise FileExistsError(f"Apareció una base en {output}; no se reemplaza")
        write_prices(ROOT/"documentacion"/"precios_demo.csv")
        gc.collect()
        temporary.rename(output)
        print("Base simulada:", output)
        for table, count in counts.items():
            print(f"{table}: {count}")
    except Exception:
        gc.collect()
        temporary.unlink(missing_ok=True)
        raise


if __name__ == "__main__":
    main()
