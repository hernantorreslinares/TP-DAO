PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS locations (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    location_type TEXT NOT NULL CHECK (location_type IN ('CD', 'LOCAL')),
    description TEXT NOT NULL DEFAULT '',
    active INTEGER NOT NULL DEFAULT 1 CHECK (active IN (0, 1))
);
CREATE UNIQUE INDEX IF NOT EXISTS one_distribution_center
    ON locations(location_type) WHERE location_type = 'CD';

CREATE TABLE IF NOT EXISTS categories (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL UNIQUE
);

CREATE TABLE IF NOT EXISTS suppliers (
    id INTEGER PRIMARY KEY,
    tax_id TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    contact TEXT NOT NULL DEFAULT '',
    active INTEGER NOT NULL DEFAULT 1 CHECK (active IN (0, 1))
);
CREATE UNIQUE INDEX IF NOT EXISTS suppliers_tax_id_canonical ON suppliers(
    UPPER(REPLACE(REPLACE(REPLACE(REPLACE(REPLACE(REPLACE(tax_id, '-', ''), '.', ''), ' ', ''), char(9), ''), char(10), ''), char(13), ''))
);

CREATE TABLE IF NOT EXISTS products (
    id INTEGER PRIMARY KEY,
    code TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    category_id INTEGER NOT NULL REFERENCES categories(id),
    price_cents INTEGER NOT NULL CHECK (price_cents >= 0),
    reference_cost_cents INTEGER NOT NULL CHECK (reference_cost_cents >= 0),
    minimum_stock INTEGER NOT NULL DEFAULT 0 CHECK (minimum_stock >= 0),
    active INTEGER NOT NULL DEFAULT 1 CHECK (active IN (0, 1))
);
CREATE TABLE IF NOT EXISTS product_suppliers (
    product_id INTEGER NOT NULL REFERENCES products(id),
    supplier_id INTEGER NOT NULL REFERENCES suppliers(id),
    PRIMARY KEY (product_id, supplier_id)
);

CREATE TABLE IF NOT EXISTS inventory_balances (
    product_id INTEGER NOT NULL REFERENCES products(id),
    location_id INTEGER NOT NULL REFERENCES locations(id),
    available_quantity INTEGER NOT NULL DEFAULT 0 CHECK (available_quantity >= 0),
    pending_quantity INTEGER NOT NULL DEFAULT 0 CHECK (pending_quantity >= 0),
    PRIMARY KEY (product_id, location_id)
);
CREATE TABLE IF NOT EXISTS inventory_movements (
    id INTEGER PRIMARY KEY,
    product_id INTEGER NOT NULL REFERENCES products(id),
    location_id INTEGER NOT NULL REFERENCES locations(id),
    quantity INTEGER NOT NULL CHECK (quantity > 0),
    condition TEXT NOT NULL CHECK (condition IN ('DISPONIBLE', 'PENDIENTE', 'MERMA')),
    operation_type TEXT NOT NULL,
    operation_id INTEGER NOT NULL,
    occurred_at TEXT NOT NULL DEFAULT (datetime('now')),
    note TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS movements_by_product_location
    ON inventory_movements(product_id, location_id, occurred_at);
CREATE UNIQUE INDEX IF NOT EXISTS one_release_per_package_product
    ON inventory_movements(operation_id, product_id) WHERE operation_type='RECEPCION_VERIFICADA';

CREATE TABLE IF NOT EXISTS replenishments (
    id INTEGER PRIMARY KEY,
    origin_location_id INTEGER NOT NULL REFERENCES locations(id),
    destination_location_id INTEGER NOT NULL REFERENCES locations(id),
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    status TEXT NOT NULL DEFAULT 'BORRADOR'
        CHECK (status IN ('BORRADOR', 'PREPARANDO', 'DESPACHADA', 'CERRADA', 'CANCELADA')),
    CHECK (origin_location_id <> destination_location_id)
);
CREATE TABLE IF NOT EXISTS replenishment_lines (
    id INTEGER PRIMARY KEY,
    replenishment_id INTEGER NOT NULL REFERENCES replenishments(id) ON DELETE RESTRICT,
    product_id INTEGER NOT NULL REFERENCES products(id),
    requested_quantity INTEGER NOT NULL CHECK (typeof(requested_quantity) = 'integer' AND requested_quantity > 0),
    allocated_quantity INTEGER NOT NULL DEFAULT 0 CHECK (
        typeof(allocated_quantity) = 'integer' AND allocated_quantity >= 0 AND allocated_quantity <= requested_quantity
    ),
    UNIQUE (replenishment_id, product_id)
);
CREATE TRIGGER IF NOT EXISTS replenishment_quantity_insert_guard BEFORE INSERT ON replenishment_lines
WHEN typeof(NEW.requested_quantity)<>'integer' OR NEW.requested_quantity<=0
  OR typeof(NEW.allocated_quantity)<>'integer' OR NEW.allocated_quantity<0
BEGIN SELECT RAISE(ABORT,'Las cantidades de reposición deben ser enteras no negativas'); END;
CREATE TRIGGER IF NOT EXISTS replenishment_quantity_update_guard BEFORE UPDATE OF requested_quantity,allocated_quantity ON replenishment_lines
WHEN typeof(NEW.requested_quantity)<>'integer' OR NEW.requested_quantity<=0
  OR typeof(NEW.allocated_quantity)<>'integer' OR NEW.allocated_quantity<0
BEGIN SELECT RAISE(ABORT,'Las cantidades de reposición deben ser enteras no negativas'); END;

CREATE TABLE IF NOT EXISTS delivery_notes (
    id INTEGER PRIMARY KEY,
    number TEXT NOT NULL UNIQUE,
    replenishment_id INTEGER NOT NULL REFERENCES replenishments(id),
    origin_location_id INTEGER NOT NULL REFERENCES locations(id),
    destination_location_id INTEGER NOT NULL REFERENCES locations(id),
    status TEXT NOT NULL DEFAULT 'Preparado'
        CHECK (status IN ('Preparado', 'Precintado', 'En tránsito', 'Recibido', 'Verificado', 'Parcialmente rechazado', 'Rechazado')),
    document_status TEXT NOT NULL DEFAULT 'Pendiente' CHECK (document_status IN ('Pendiente', 'Verificado', 'Rechazado')),
    document_verified_at TEXT,
    legacy_stock_exception INTEGER NOT NULL DEFAULT 0 CHECK (legacy_stock_exception IN (0, 1)),
    dispatched_at TEXT,
    received_at TEXT
);
CREATE TABLE IF NOT EXISTS packages (
    id INTEGER PRIMARY KEY,
    delivery_note_id INTEGER NOT NULL REFERENCES delivery_notes(id),
    identifier TEXT NOT NULL UNIQUE,
    seal_code TEXT UNIQUE,
    status TEXT NOT NULL DEFAULT 'Preparado'
        CHECK (status IN ('Preparado', 'Precintado', 'En tránsito', 'Recibido', 'Verificado', 'Rechazado')),
    seal_check TEXT CHECK (seal_check IN ('INTACTO', 'VIOLADO')),
    prepared_at TEXT NOT NULL DEFAULT (datetime('now')),
    sealed_at TEXT,
    dispatched_at TEXT,
    received_at TEXT,
    transition_actor TEXT NOT NULL DEFAULT 'Operador local',
    transition_note TEXT NOT NULL DEFAULT '',
    CHECK ((status = 'Preparado') OR seal_code IS NOT NULL),
    CHECK ((status NOT IN ('Recibido', 'Verificado', 'Rechazado')) OR seal_check IS NOT NULL),
    CHECK (status <> 'Verificado' OR seal_check = 'INTACTO'),
    CHECK (status <> 'Rechazado' OR seal_check = 'VIOLADO')
);
CREATE TABLE IF NOT EXISTS package_lines (
    id INTEGER PRIMARY KEY,
    package_id INTEGER NOT NULL REFERENCES packages(id) ON DELETE RESTRICT,
    replenishment_line_id INTEGER NOT NULL REFERENCES replenishment_lines(id),
    quantity INTEGER NOT NULL CHECK (typeof(quantity) = 'integer' AND quantity > 0),
    UNIQUE (package_id, replenishment_line_id)
);
DROP TRIGGER IF EXISTS package_line_total_insert_guard;
DROP TRIGGER IF EXISTS package_line_total_update_guard;
DROP TRIGGER IF EXISTS package_line_allocation_insert;
DROP TRIGGER IF EXISTS package_line_allocation_update;
DROP TRIGGER IF EXISTS package_line_allocation_delete;
CREATE TRIGGER package_line_total_insert_guard
BEFORE INSERT ON package_lines
WHEN COALESCE((SELECT SUM(pl.quantity) FROM package_lines pl
               JOIN packages p ON p.id=pl.package_id
               WHERE pl.replenishment_line_id = NEW.replenishment_line_id AND p.status <> 'Rechazado'), 0) + NEW.quantity >
     (SELECT requested_quantity FROM replenishment_lines WHERE id = NEW.replenishment_line_id)
BEGIN
    SELECT RAISE(ABORT, 'El embalaje total supera la cantidad solicitada');
END;
CREATE TRIGGER package_line_total_update_guard
BEFORE UPDATE OF package_id, replenishment_line_id, quantity ON package_lines
WHEN COALESCE((SELECT SUM(pl.quantity) FROM package_lines pl
               JOIN packages p ON p.id=pl.package_id
               WHERE pl.replenishment_line_id = NEW.replenishment_line_id AND pl.id <> OLD.id
                 AND p.status <> 'Rechazado'), 0) + NEW.quantity >
     (SELECT requested_quantity FROM replenishment_lines WHERE id = NEW.replenishment_line_id)
BEGIN
    SELECT RAISE(ABORT, 'El embalaje total supera la cantidad solicitada');
END;
-- El saldo embalado de la línea refleja el contenido de todos sus bultos.
CREATE TRIGGER package_line_allocation_insert
AFTER INSERT ON package_lines
BEGIN
    UPDATE replenishment_lines
    SET allocated_quantity = COALESCE((SELECT SUM(pl.quantity) FROM package_lines pl
        JOIN packages p ON p.id=pl.package_id WHERE pl.replenishment_line_id = NEW.replenishment_line_id
        AND p.status <> 'Rechazado'), 0)
    WHERE id = NEW.replenishment_line_id;
END;
CREATE TRIGGER package_line_allocation_update
AFTER UPDATE OF replenishment_line_id, quantity ON package_lines
BEGIN
    UPDATE replenishment_lines
    SET allocated_quantity = COALESCE((SELECT SUM(pl.quantity) FROM package_lines pl
        JOIN packages p ON p.id=pl.package_id WHERE pl.replenishment_line_id = OLD.replenishment_line_id
        AND p.status <> 'Rechazado'), 0)
    WHERE id = OLD.replenishment_line_id;
    UPDATE replenishment_lines
    SET allocated_quantity = COALESCE((SELECT SUM(pl.quantity) FROM package_lines pl
        JOIN packages p ON p.id=pl.package_id WHERE pl.replenishment_line_id = NEW.replenishment_line_id
        AND p.status <> 'Rechazado'), 0)
    WHERE id = NEW.replenishment_line_id;
END;
CREATE TRIGGER package_line_allocation_delete
AFTER DELETE ON package_lines
BEGIN
    UPDATE replenishment_lines
    SET allocated_quantity = COALESCE((SELECT SUM(pl.quantity) FROM package_lines pl
        JOIN packages p ON p.id=pl.package_id WHERE pl.replenishment_line_id = OLD.replenishment_line_id
        AND p.status <> 'Rechazado'), 0)
    WHERE id = OLD.replenishment_line_id;
END;
DROP TRIGGER IF EXISTS package_line_insert_guard;
DROP TRIGGER IF EXISTS package_line_update_guard;
DROP TRIGGER IF EXISTS package_line_delete_guard;
CREATE TRIGGER package_line_insert_guard
BEFORE INSERT ON package_lines
WHEN typeof(NEW.quantity) <> 'integer' OR NEW.quantity <= 0
  OR (SELECT status FROM packages WHERE id=NEW.package_id) <> 'Preparado'
  OR EXISTS (SELECT 1 FROM packages p2 JOIN packages p1 ON p1.delivery_note_id=p2.delivery_note_id
             WHERE p1.id=NEW.package_id AND p2.status NOT IN ('Preparado','Precintado'))
  OR (SELECT dn.replenishment_id FROM packages p JOIN delivery_notes dn ON dn.id=p.delivery_note_id
      WHERE p.id=NEW.package_id) IS NOT (SELECT replenishment_id FROM replenishment_lines WHERE id=NEW.replenishment_line_id)
BEGIN
    SELECT RAISE(ABORT, 'Contenido inválido: bulto no preparado, cantidad o reposición incorrecta');
END;
CREATE TRIGGER package_line_update_guard
BEFORE UPDATE ON package_lines
WHEN typeof(NEW.quantity) <> 'integer' OR NEW.quantity <= 0
  OR (SELECT status FROM packages WHERE id=OLD.package_id) <> 'Preparado'
  OR (SELECT status FROM packages WHERE id=NEW.package_id) <> 'Preparado'
  OR EXISTS (SELECT 1 FROM packages p2 JOIN packages p1 ON p1.delivery_note_id=p2.delivery_note_id
             WHERE p1.id=NEW.package_id AND p2.status NOT IN ('Preparado','Precintado'))
  OR (SELECT dn.replenishment_id FROM packages p JOIN delivery_notes dn ON dn.id=p.delivery_note_id
      WHERE p.id=NEW.package_id) IS NOT (SELECT replenishment_id FROM replenishment_lines WHERE id=NEW.replenishment_line_id)
BEGIN
    SELECT RAISE(ABORT, 'Contenido inválido: bulto no preparado, cantidad o reposición incorrecta');
END;
CREATE TRIGGER package_line_delete_guard
BEFORE DELETE ON package_lines
WHEN (SELECT status FROM packages WHERE id=OLD.package_id) <> 'Preparado'
  OR EXISTS (SELECT 1 FROM packages p2 JOIN packages p1 ON p1.delivery_note_id=p2.delivery_note_id
             WHERE p1.id=OLD.package_id AND p2.status NOT IN ('Preparado','Precintado'))
BEGIN
    SELECT RAISE(ABORT, 'Solo se puede modificar un bulto Preparado');
END;
CREATE TRIGGER IF NOT EXISTS package_insert_guard
BEFORE INSERT ON packages
WHEN (SELECT document_status FROM delivery_notes WHERE id=NEW.delivery_note_id) <> 'Pendiente'
  OR EXISTS (SELECT 1 FROM packages p WHERE p.delivery_note_id=NEW.delivery_note_id
             AND p.status NOT IN ('Preparado','Precintado'))
BEGIN
    SELECT RAISE(ABORT, 'El remito ya inició su despacho o está cerrado');
END;
CREATE TRIGGER IF NOT EXISTS package_rejected_allocation_refresh
AFTER UPDATE OF status ON packages
WHEN NEW.status='Rechazado'
BEGIN
    UPDATE replenishment_lines SET allocated_quantity=COALESCE((
        SELECT SUM(pl.quantity) FROM package_lines pl JOIN packages p ON p.id=pl.package_id
        WHERE pl.replenishment_line_id=replenishment_lines.id AND p.status <> 'Rechazado'),0)
    WHERE id IN (SELECT replenishment_line_id FROM package_lines WHERE package_id=NEW.id);
END;
CREATE TABLE IF NOT EXISTS package_status_history (
    id INTEGER PRIMARY KEY,
    package_id INTEGER NOT NULL REFERENCES packages(id) ON DELETE RESTRICT,
    status TEXT NOT NULL CHECK (status IN ('Preparado', 'Precintado', 'En tránsito', 'Recibido', 'Verificado', 'Rechazado')),
    occurred_at TEXT NOT NULL DEFAULT (datetime('now')),
    actor TEXT NOT NULL DEFAULT 'Operador local',
    note TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS sales (
    id INTEGER PRIMARY KEY,
    location_id INTEGER NOT NULL REFERENCES locations(id),
    occurred_at TEXT NOT NULL DEFAULT (datetime('now')),
    status TEXT NOT NULL DEFAULT 'CONFIRMADA' CHECK (status = 'CONFIRMADA'),
    total_cents INTEGER NOT NULL CHECK (total_cents > 0)
);
CREATE TABLE IF NOT EXISTS sale_lines (
    id INTEGER PRIMARY KEY,
    sale_id INTEGER NOT NULL REFERENCES sales(id) ON DELETE RESTRICT,
    product_id INTEGER NOT NULL REFERENCES products(id),
    quantity INTEGER NOT NULL CHECK (typeof(quantity)='integer' AND quantity > 0),
    unit_price_cents INTEGER NOT NULL CHECK (unit_price_cents >= 0),
    unit_cost_cents INTEGER NOT NULL CHECK (unit_cost_cents >= 0),
    UNIQUE (sale_id, product_id)
);
CREATE TABLE IF NOT EXISTS receipts (
    id INTEGER PRIMARY KEY,
    sale_id INTEGER NOT NULL UNIQUE REFERENCES sales(id) ON DELETE RESTRICT,
    number TEXT NOT NULL UNIQUE,
    issued_at TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE TABLE IF NOT EXISTS payments (
    id INTEGER PRIMARY KEY,
    sale_id INTEGER NOT NULL REFERENCES sales(id) ON DELETE RESTRICT,
    method TEXT NOT NULL CHECK (method IN ('EFECTIVO','DEBITO','CREDITO','TRANSFERENCIA','OTRO')),
    amount_cents INTEGER NOT NULL CHECK (typeof(amount_cents)='integer' AND amount_cents > 0),
    paid_at TEXT NOT NULL DEFAULT (datetime('now')),
    reference TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS cash_movements (
    id INTEGER PRIMARY KEY,
    location_id INTEGER NOT NULL REFERENCES locations(id),
    movement_type TEXT NOT NULL CHECK (movement_type IN ('COBRO','REINTEGRO')),
    method TEXT NOT NULL CHECK (method IN ('EFECTIVO','DEBITO','CREDITO','TRANSFERENCIA','OTRO')),
    amount_cents INTEGER NOT NULL CHECK (amount_cents > 0),
    occurred_at TEXT NOT NULL DEFAULT (datetime('now')),
    sale_id INTEGER REFERENCES sales(id),
    refund_id INTEGER,
    CHECK ((sale_id IS NOT NULL) <> (refund_id IS NOT NULL))
);
CREATE TABLE IF NOT EXISTS refunds (
    id INTEGER PRIMARY KEY,
    sale_id INTEGER NOT NULL REFERENCES sales(id) ON DELETE RESTRICT,
    occurred_at TEXT NOT NULL DEFAULT (datetime('now')),
    reason TEXT NOT NULL DEFAULT '',
    total_cents INTEGER NOT NULL CHECK (total_cents > 0)
);
CREATE TABLE IF NOT EXISTS refund_lines (
    id INTEGER PRIMARY KEY,
    refund_id INTEGER NOT NULL REFERENCES refunds(id) ON DELETE RESTRICT,
    sale_line_id INTEGER NOT NULL REFERENCES sale_lines(id),
    quantity INTEGER NOT NULL CHECK (typeof(quantity)='integer' AND quantity > 0),
    amount_cents INTEGER NOT NULL CHECK (amount_cents > 0),
    condition TEXT NOT NULL CHECK (condition IN ('VENDIBLE','DANADO'))
);
CREATE INDEX IF NOT EXISTS sales_by_location_date ON sales(location_id, occurred_at);
CREATE INDEX IF NOT EXISTS cash_by_date_location ON cash_movements(occurred_at, location_id, method);
CREATE INDEX IF NOT EXISTS package_history_timeline
    ON package_status_history(package_id, occurred_at, id);

CREATE TRIGGER IF NOT EXISTS package_history_no_update
BEFORE UPDATE ON package_status_history BEGIN
    SELECT RAISE(ABORT, 'El historial de estados es inmutable');
END;
CREATE TRIGGER IF NOT EXISTS package_history_no_delete
BEFORE DELETE ON package_status_history BEGIN
    SELECT RAISE(ABORT, 'El historial de estados es inmutable');
END;

-- Reemplazar reglas de versiones anteriores que controlaban el precinto
-- en el remito en lugar de hacerlo por bulto.
DROP TRIGGER IF EXISTS package_status_step_guard;
DROP TRIGGER IF EXISTS package_verification_guard;
CREATE TRIGGER package_status_step_guard
BEFORE UPDATE OF status ON packages
WHEN NOT (
    (OLD.status = 'Preparado' AND NEW.status = 'Precintado') OR
    (OLD.status = 'Precintado' AND NEW.status = 'En tránsito') OR
    (OLD.status = 'En tránsito' AND NEW.status = 'Recibido') OR
    (OLD.status = 'Recibido' AND NEW.status IN ('Verificado', 'Rechazado'))
)
BEGIN
    SELECT RAISE(ABORT, 'Transición de estado de bulto inválida');
END;

CREATE TRIGGER IF NOT EXISTS package_seal_content_guard
BEFORE UPDATE OF status ON packages
WHEN NEW.status='Precintado' AND NOT EXISTS (SELECT 1 FROM package_lines WHERE package_id=NEW.id)
BEGIN
    SELECT RAISE(ABORT, 'No se puede precintar un bulto vacío');
END;

CREATE TRIGGER IF NOT EXISTS package_dispatch_manifest_guard
BEFORE UPDATE OF status ON packages
WHEN NEW.status='En tránsito' AND EXISTS (
    SELECT 1 FROM packages sibling WHERE sibling.delivery_note_id=NEW.delivery_note_id
    AND sibling.status='Preparado')
BEGIN
    SELECT RAISE(ABORT,'Precintá todos los bultos antes del despacho');
END;

DROP TRIGGER IF EXISTS delivery_note_document_verification_guard;
CREATE TRIGGER delivery_note_document_verification_guard
BEFORE UPDATE OF document_status ON delivery_notes
WHEN NEW.document_status='Verificado' AND OLD.document_status<>'Verificado' AND (
    NOT EXISTS (SELECT 1 FROM packages WHERE delivery_note_id=NEW.id AND status='Verificado')
)
BEGIN
    SELECT RAISE(ABORT, 'El control del remito requiere un bulto verificado');
END;

CREATE TRIGGER IF NOT EXISTS verified_stock_movement_guard
BEFORE INSERT ON inventory_movements
WHEN NEW.operation_type='RECEPCION_VERIFICADA' AND (
    (SELECT p.status FROM packages p WHERE p.id=NEW.operation_id) IS NOT 'Verificado'
    OR (SELECT dn.document_status FROM packages p JOIN delivery_notes dn ON dn.id=p.delivery_note_id
        WHERE p.id=NEW.operation_id) IS NOT 'Verificado'
)
BEGIN
    SELECT RAISE(ABORT, 'Remito y bulto deben estar verificados antes de habilitar stock');
END;

CREATE TRIGGER package_verification_guard
BEFORE UPDATE OF status ON packages
WHEN (NEW.status = 'Verificado' AND (
    NEW.seal_check IS NOT 'INTACTO'
)) OR (NEW.status = 'Rechazado' AND (
    NEW.seal_check IS NOT 'VIOLADO'
))
BEGIN
    SELECT RAISE(ABORT, 'El resultado debe coincidir con el control del precinto');
END;

CREATE TRIGGER IF NOT EXISTS package_initial_history
AFTER INSERT ON packages
BEGIN
    INSERT INTO package_status_history(package_id, status, occurred_at)
    VALUES (NEW.id, NEW.status, NEW.prepared_at);
END;

CREATE TRIGGER IF NOT EXISTS package_state_history_insert
AFTER UPDATE OF status ON packages
WHEN OLD.status <> NEW.status
BEGIN
    INSERT INTO package_status_history(package_id, status, actor, note)
    VALUES (NEW.id, NEW.status, NEW.transition_actor, NEW.transition_note);
END;

-- El remito refleja el avance global, pero no decide qué cantidades se habilitan.
-- Verificado solo cuando todos sus bultos están verificados; resultados mixtos
-- se expresan como Parcialmente rechazado una vez recibidos todos los bultos.
DROP TRIGGER IF EXISTS delivery_note_status_refresh;
DROP TRIGGER IF EXISTS delivery_note_status_refresh_on_package_insert;
CREATE TRIGGER IF NOT EXISTS delivery_note_status_refresh
AFTER UPDATE OF status ON packages
BEGIN
    UPDATE delivery_notes
    SET status = CASE
        WHEN EXISTS (SELECT 1 FROM packages p WHERE p.delivery_note_id = NEW.delivery_note_id AND p.status = 'Preparado') THEN 'Preparado'
        WHEN EXISTS (SELECT 1 FROM packages p WHERE p.delivery_note_id = NEW.delivery_note_id AND p.status = 'Precintado') THEN 'Precintado'
        WHEN EXISTS (SELECT 1 FROM packages p WHERE p.delivery_note_id = NEW.delivery_note_id AND p.status = 'En tránsito') THEN 'En tránsito'
        WHEN EXISTS (SELECT 1 FROM packages p WHERE p.delivery_note_id = NEW.delivery_note_id AND p.status = 'Recibido') THEN 'Recibido'
        WHEN EXISTS (SELECT 1 FROM packages p WHERE p.delivery_note_id = NEW.delivery_note_id AND p.status = 'Rechazado')
             AND NOT EXISTS (SELECT 1 FROM packages p WHERE p.delivery_note_id = NEW.delivery_note_id AND p.status NOT IN ('Verificado', 'Rechazado'))
            THEN CASE WHEN EXISTS (SELECT 1 FROM packages p WHERE p.delivery_note_id = NEW.delivery_note_id AND p.status = 'Verificado')
                      THEN 'Parcialmente rechazado' ELSE 'Rechazado' END
        WHEN NOT EXISTS (SELECT 1 FROM packages p WHERE p.delivery_note_id = NEW.delivery_note_id AND p.status <> 'Verificado')
            THEN 'Verificado'
        WHEN NOT EXISTS (SELECT 1 FROM packages p WHERE p.delivery_note_id = NEW.delivery_note_id AND p.status NOT IN ('Verificado', 'Rechazado'))
            THEN 'Rechazado'
        ELSE status
    END
    WHERE id = NEW.delivery_note_id;
END;

CREATE TRIGGER IF NOT EXISTS delivery_note_status_refresh_on_package_insert
AFTER INSERT ON packages
BEGIN
    UPDATE delivery_notes
    SET status = CASE
        WHEN EXISTS (SELECT 1 FROM packages p WHERE p.delivery_note_id = NEW.delivery_note_id AND p.status = 'Preparado') THEN 'Preparado'
        WHEN EXISTS (SELECT 1 FROM packages p WHERE p.delivery_note_id = NEW.delivery_note_id AND p.status = 'Precintado') THEN 'Precintado'
        WHEN EXISTS (SELECT 1 FROM packages p WHERE p.delivery_note_id = NEW.delivery_note_id AND p.status = 'En tránsito') THEN 'En tránsito'
        WHEN EXISTS (SELECT 1 FROM packages p WHERE p.delivery_note_id = NEW.delivery_note_id AND p.status = 'Recibido') THEN 'Recibido'
        WHEN EXISTS (SELECT 1 FROM packages p WHERE p.delivery_note_id = NEW.delivery_note_id AND p.status = 'Verificado')
             AND EXISTS (SELECT 1 FROM packages p WHERE p.delivery_note_id = NEW.delivery_note_id AND p.status = 'Rechazado') THEN 'Parcialmente rechazado'
        WHEN EXISTS (SELECT 1 FROM packages p WHERE p.delivery_note_id = NEW.delivery_note_id AND p.status = 'Rechazado') THEN 'Rechazado'
        WHEN EXISTS (SELECT 1 FROM packages p WHERE p.delivery_note_id = NEW.delivery_note_id AND p.status = 'Verificado') THEN 'Verificado'
        ELSE 'Preparado'
    END
    WHERE id = NEW.delivery_note_id;
END;

CREATE TRIGGER IF NOT EXISTS delivery_note_initial_status
AFTER INSERT ON delivery_notes
BEGIN
    UPDATE delivery_notes SET status = 'Preparado' WHERE id = NEW.id;
END;
