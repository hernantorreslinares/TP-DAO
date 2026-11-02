"""Carga datos de muestra en la base local, sin borrar registros existentes.

Uso desde appVentas/: python seed_demo.py
Se puede volver a ejecutar: identifica los ejemplos por sus códigos y números.
Las altas y transiciones de negocio pasan por los servicios existentes.
"""

from collections import defaultdict

from inventario.database import connect, default_database_path, initialize_database
from inventario.identifiers import normalize_tax_id
from inventario.domain import PaymentInput, RefundLineInput, SaleLineInput
from inventario.sales_service import SalesService
from inventario.services import InventoryService


CATEGORIES = ("Almacén", "Bebidas", "Lácteos")
SUPPLIERS = (
    ("CUIT-001", "Distribuidora Norte", "norte@ejemplo.local"),
    ("CUIT-002", "Mayorista Sur", "sur@ejemplo.local"),
    ("CUIT-003", "Lácteos del Valle", "valle@ejemplo.local"),
)
PRODUCTS = (
    # SKU, nombre, categoría, precio/costo en centavos, mínimo, proveedores
    ("CAF-250", "Café molido 250 g", 0, 5500, 3200, 8, (0,)),
    ("ARR-1000", "Arroz largo fino 1 kg", 0, 2200, 1250, 10, (0, 1)),
    ("ACE-900", "Aceite girasol 900 ml", 0, 4200, 2700, 7, (1,)),
    ("GAL-180", "Galletitas 180 g", 0, 1400, 750, 12, (1,)),
    ("YER-500", "Yerba mate 500 g", 1, 3900, 2250, 6, (0,)),
    ("LEC-1000", "Leche entera 1 l", 2, 1800, 1050, 9, (2,)),
)

# Cada remito tiene uno o más bultos. El estado objetivo permite recorrer la UI.
SHIPMENTS = (
    ("REM-001", "centro", (
        ("BUL-M-001", "Verificado", {"CAF-250": 30, "ARR-1000": 20}),
        ("BUL-M-002", "Rechazado", {"CAF-250": 5, "ACE-900": 10}),
    )),
    ("REM-002", "centro", (
        ("BUL-M-003", "Verificado", {"LEC-1000": 25, "YER-500": 15, "ARR-1000": 10}),
    )),
    ("REM-003", "norte", (
        ("BUL-M-004", "Verificado", {"CAF-250": 20, "ACE-900": 15, "GAL-180": 18}),
        ("BUL-M-005", "Recibido", {"LEC-1000": 12, "YER-500": 8}),
    )),
    ("REM-004", "norte", (
        ("BUL-M-006", "En tránsito", {"GAL-180": 10}),
    )),
    ("REM-005", "centro", (
        ("BUL-M-007", "Preparado", {"GAL-180": 12}),
    )),
    ("REM-006", "norte", (
        ("BUL-M-008", "Verificado", {"CAF-250": 3, "ACE-900": 5, "GAL-180": 6}),
    )),
)


LEGACY_PRODUCT_CODES = {
    "DEMO-CAFE": "CAF-250", "DEMO-ARROZ": "ARR-1000",
    "DEMO-ACEITE": "ACE-900", "DEMO-GALLET": "GAL-180",
    "DEMO-YERBA": "YER-500", "DEMO-LECHE": "LEC-1000",
}


def rename_legacy_identifiers(database_path):
    """Renombra ejemplos antiguos sin crear registros ni cambiar sus relaciones."""
    prefixes = (
        ("suppliers", "tax_id", "DEMO-CUIT-", "CUIT-"),
        ("delivery_notes", "number", "DEMO-R-", "REM-"),
        ("packages", "identifier", "DEMO-B-", "BUL-M-"),
        ("packages", "seal_code", "DEMO-PREC-", "PREC-M-"),
        ("receipts", "number", "DEMO-T-", "COMP-"),
    )
    with connect(database_path) as db:
        for table, column, old_prefix, new_prefix in prefixes:
            rows = db.execute(f"SELECT id, {column} FROM {table} WHERE {column} LIKE 'DEMO-%'").fetchall()
            for row in rows:
                old = row[column]
                if old.startswith(old_prefix):
                    new = new_prefix + old[len(old_prefix):]
                else:
                    new = "EJ-" + old[len("DEMO-"):]
                db.execute(f"UPDATE {table} SET {column}=? WHERE id=?", (new, row["id"]))
        for row in db.execute("SELECT id, code FROM products WHERE code LIKE 'DEMO-%'").fetchall():
            old = row["code"]
            new = LEGACY_PRODUCT_CODES.get(old, "SKU-" + old[len("DEMO-"):])
            db.execute("UPDATE products SET code=? WHERE id=?", (new, row["id"]))
        for table in ("locations", "categories", "suppliers", "products"):
            rows = db.execute(f"SELECT id, name FROM {table} WHERE name LIKE '% (demo)'").fetchall()
            for row in rows:
                if row["name"].endswith(" (demo)"):
                    db.execute(f"UPDATE {table} SET name=? WHERE id=?",
                               (row["name"][:-len(" (demo)")], row["id"]))
        db.execute("UPDATE packages SET transition_actor='Carga de muestra' WHERE transition_actor='Carga demo'")


def find_id(database_path, table, column, value):
    """Consulta puntual para que la carga sea repetible; no modifica datos."""
    if (table, column) not in {
        ("locations", "name"), ("categories", "name"),
        ("suppliers", "tax_id"), ("products", "code"),
        ("delivery_notes", "number"), ("packages", "identifier"),
        ("receipts", "number"),
    }:
        raise ValueError("Búsqueda no admitida")
    with connect(database_path) as db:
        if table == "suppliers":
            row = db.execute("""SELECT id FROM suppliers WHERE
                UPPER(REPLACE(REPLACE(REPLACE(REPLACE(REPLACE(REPLACE(tax_id,'-',''),'.',''),' ',''),char(9),''),char(10),''),char(13),''))=?""",
                (normalize_tax_id(value),)).fetchone()
        else:
            row = db.execute(f"SELECT id FROM {table} WHERE {column}=?", (value,)).fetchone()
        return row[0] if row else None


def ensure_catalog(inventory, database_path):
    locations = inventory.locations()
    cd = next((row["id"] for row in locations if row["location_type"] == "CD"), None)
    if cd is None:
        cd = inventory.create_location("Centro de Distribución", "CD", "Origen de reposiciones de muestra")

    stores = {}
    for key, name, description in (
        ("centro", "Local Centro", "Sucursal de muestra del centro"),
        ("norte", "Local Norte", "Sucursal de muestra de la zona norte"),
    ):
        stores[key] = find_id(database_path, "locations", "name", name)
        if stores[key] is None:
            stores[key] = inventory.create_location(name, "LOCAL", description)

    categories = []
    for name in CATEGORIES:
        category_id = find_id(database_path, "categories", "name", name)
        categories.append(category_id or inventory.create_category(name))

    suppliers = []
    for tax_id, name, contact in SUPPLIERS:
        supplier_id = find_id(database_path, "suppliers", "tax_id", tax_id)
        suppliers.append(supplier_id or inventory.create_supplier(tax_id, name, contact))

    products = {}
    for code, name, category_index, price, cost, minimum, supplier_indices in PRODUCTS:
        product_id = find_id(database_path, "products", "code", code)
        if product_id is None:
            product_id = inventory.create_product(
                code, name, categories[category_index], price, cost, minimum,
                [suppliers[index] for index in supplier_indices],
            )
        products[code] = product_id
    return stores, products


def ensure_shipments(inventory, database_path, stores, products):
    for note_number, destination, packages in SHIPMENTS:
        note_id = find_id(database_path, "delivery_notes", "number", note_number)
        if note_id is None:
            totals = defaultdict(int)
            for _, _, contents in packages:
                for code, quantity in contents.items():
                    totals[code] += quantity
            order_id = inventory.create_replenishment(
                stores[destination], [(products[code], quantity) for code, quantity in totals.items()]
            )
            note_id = inventory.create_delivery_note(order_id, note_number)
        else:
            with connect(database_path) as db:
                order_id = db.execute("SELECT replenishment_id FROM delivery_notes WHERE id=?", (note_id,)).fetchone()[0]
        order_lines = {row["code"]: row["id"] for row in inventory.replenishment_lines(order_id)}

        # El manifiesto se cierra antes del primer despacho.
        prepared = []
        for identifier, target_status, contents in packages:
            package_id = find_id(database_path, "packages", "identifier", identifier)
            if package_id is None:
                package_id = inventory.create_package(note_id, identifier)
            current = next(row for row in inventory.packages() if row["id"] == package_id)
            if current["delivery_note_id"] != note_id:
                raise ValueError(f"El bulto {identifier} pertenece a otro remito")
            if current["status"] == "Preparado":
                packed = {row["code"] for row in inventory.package_lines(package_id)}
                for code, quantity in contents.items():
                    if code not in packed:
                        inventory.add_package_line(package_id, order_lines[code], quantity)
                if target_status != "Preparado":
                    inventory.seal_package(package_id, f"PREC-M-{identifier[-3:]}", "Carga de muestra")
                    current = next(row for row in inventory.packages() if row["id"] == package_id)
            prepared.append((package_id, target_status))
        for package_id, target_status in prepared:
            current = next(row for row in inventory.packages() if row["id"] == package_id)
            if current["status"] == "Precintado" and target_status not in ("Preparado", "Precintado"):
                inventory.dispatch_package(package_id, "Carga de muestra")
                current = next(row for row in inventory.packages() if row["id"] == package_id)
            if current["status"] == "En tránsito" and target_status in ("Recibido", "Verificado", "Rechazado"):
                inventory.receive_package(package_id, target_status != "Rechazado", "Carga de muestra")
                current = next(row for row in inventory.packages() if row["id"] == package_id)
            if current["status"] == "Recibido" and target_status == "Verificado":
                inventory.verify_package(package_id, "Carga de muestra")
        note = next(row for row in inventory.delivery_notes() if row["id"] == note_id)
        if note["document_status"] == "Pendiente" and note["status"] in ("Verificado", "Parcialmente rechazado", "Rechazado"):
            inventory.verify_delivery_note(note_id, "Carga de muestra")


def ensure_sales(inventory, sales, database_path, stores, products):
    first_receipt = "COMP-001"
    sale_id = None
    with connect(database_path) as db:
        row = db.execute("SELECT sale_id FROM receipts WHERE number=?", (first_receipt,)).fetchone()
        if row:
            sale_id = row[0]
    if sale_id is None:
        sale_id = sales.register_sale(
            stores["centro"],
            [SaleLineInput(products["CAF-250"], 2), SaleLineInput(products["ARR-1000"], 3),
             SaleLineInput(products["LEC-1000"], 1)],
            [PaymentInput("EFECTIVO", 10000), PaymentInput("DEBITO", 9400)],
            receipt_number=first_receipt,
        )
    if find_id(database_path, "receipts", "number", "COMP-002") is None:
        sales.register_sale(
            stores["norte"],
            [SaleLineInput(products["CAF-250"], 1), SaleLineInput(products["ACE-900"], 2),
             SaleLineInput(products["GAL-180"], 3)],
            [PaymentInput("TRANSFERENCIA", 18100)],
            receipt_number="COMP-002",
        )
    with connect(database_path) as db:
        refunded = db.execute("SELECT id FROM refunds WHERE sale_id=? AND reason=?", (sale_id, "Devolución de muestra"))
        has_refund = refunded.fetchone() is not None
    if not has_refund:
        sale_lines = {row["code"]: row["id"] for row in sales.sale_lines(sale_id)}
        sales.refund_sale(
            sale_id,
            [RefundLineInput(sale_lines["ARR-1000"], 1, "VENDIBLE"),
             RefundLineInput(sale_lines["CAF-250"], 1, "DANADO")],
            "EFECTIVO", "Devolución de muestra",
        )


def main():
    database_path = initialize_database(default_database_path())
    rename_legacy_identifiers(database_path)
    inventory = InventoryService(database_path)
    sales = SalesService(database_path)
    stores, products = ensure_catalog(inventory, database_path)
    ensure_shipments(inventory, database_path, stores, products)
    ensure_sales(inventory, sales, database_path, stores, products)
    print(f"Datos de muestra listos en {database_path}")
    print("2 locales, 3 categorías, 3 proveedores, 6 productos")
    print("6 remitos, 8 bultos en estados distintos, 2 ventas y 1 devolución")
    print("Se puede ejecutar de nuevo sin duplicar los ejemplos.")


if __name__ == "__main__":
    main()
