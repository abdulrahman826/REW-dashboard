"""Schema step 6 -> 7 (spec C.5, C.6, D.4, phase 5): materials grow a kind and an active flag, inventory items, the
append-only stock ledger, opening stock, stock counts and the lines of a supplier bill.

Frozen SQL (same rule as schema_v5/6). Stock on hand is never stored: it is the sum of the ledger. The ledger, the bill
lines, the finalized opening stock and the counts are append-only (triggers), so stock history cannot be rewritten even
by a code mistake; a correction is a new movement."""

VOID = ""   # the ledger has no void columns: a correction is a compensating movement

MATERIAL_COLUMNS = [
    "kind VARCHAR(20) NOT NULL DEFAULT 'sheet metal'",
    "active BOOLEAN NOT NULL DEFAULT 1",
]

MOVEMENT_TYPES = ("opening", "purchase", "purchase_reversal", "issue", "offcut_in", "adjust_plus", "adjust_minus",
                  "damage_job", "damage_general", "count_correction", "return_unused", "reclass_out", "reclass_in")
_TYPES = ",".join(f"'{t}'" for t in MOVEMENT_TYPES)

TABLES = [
    """CREATE TABLE IF NOT EXISTS material_density_history (
        id INTEGER NOT NULL PRIMARY KEY, material_id INTEGER NOT NULL REFERENCES materials (id), density VARCHAR NOT NULL,
        effective_from DATE NOT NULL, changed_by INTEGER REFERENCES users (id), changed_at DATETIME NOT NULL)""",
    """CREATE TABLE IF NOT EXISTS inventory_items (
        id INTEGER NOT NULL PRIMARY KEY, material_id INTEGER NOT NULL REFERENCES materials (id),
        thickness_mm VARCHAR NOT NULL, length_in VARCHAR NOT NULL, width_in VARCHAR NOT NULL,
        kind VARCHAR(8) NOT NULL CHECK (kind IN ('sheet','offcut')), label VARCHAR(160) NOT NULL,
        min_stock_qty INTEGER CHECK (min_stock_qty IS NULL OR min_stock_qty >= 0), irregular BOOLEAN NOT NULL,
        active BOOLEAN NOT NULL, created_by INTEGER REFERENCES users (id), created_at DATETIME NOT NULL)""",
    """CREATE TABLE IF NOT EXISTS purchase_lines (
        id INTEGER NOT NULL PRIMARY KEY, purchase_id INTEGER NOT NULL REFERENCES purchases (id),
        item_id INTEGER NOT NULL REFERENCES inventory_items (id),
        billing_unit VARCHAR(5) NOT NULL CHECK (billing_unit IN ('kg','sheet')), billed_qty VARCHAR NOT NULL,
        unit_price VARCHAR NOT NULL, line_amount_paise INTEGER NOT NULL CHECK (line_amount_paise > 0),
        received_sheets INTEGER NOT NULL CHECK (received_sheets > 0), weight_calc_kg VARCHAR NOT NULL,
        density_used VARCHAR NOT NULL, weight_measured_kg VARCHAR,
        weight_basis VARCHAR(10) NOT NULL CHECK (weight_basis IN ('calculated','measured')),
        allocated_charges_paise INTEGER NOT NULL CHECK (allocated_charges_paise >= 0),
        landed_cost_paise INTEGER NOT NULL CHECK (landed_cost_paise > 0),
        cost_per_sheet_paise INTEGER NOT NULL, created_by INTEGER NOT NULL REFERENCES users (id),
        created_at DATETIME NOT NULL)""",
    """CREATE TABLE IF NOT EXISTS opening_stock_sessions (
        id INTEGER NOT NULL PRIMARY KEY, count_date DATE NOT NULL,
        status VARCHAR(9) NOT NULL CHECK (status IN ('draft','finalized')), note TEXT,
        counted_by INTEGER NOT NULL REFERENCES users (id), created_at DATETIME NOT NULL,
        finalized_by INTEGER REFERENCES users (id), finalized_at DATETIME)""",
    """CREATE TABLE IF NOT EXISTS opening_stock_lines (
        id INTEGER NOT NULL PRIMARY KEY, session_id INTEGER NOT NULL REFERENCES opening_stock_sessions (id),
        item_id INTEGER NOT NULL REFERENCES inventory_items (id), qty INTEGER NOT NULL CHECK (qty > 0),
        unit_cost_paise INTEGER CHECK (unit_cost_paise IS NULL OR unit_cost_paise >= 0), weight_kg VARCHAR, note TEXT,
        CONSTRAINT uq_opening_line UNIQUE (session_id, item_id))""",
    """CREATE TABLE IF NOT EXISTS stock_counts (
        id INTEGER NOT NULL PRIMARY KEY, count_date DATE NOT NULL, note TEXT,
        created_by INTEGER NOT NULL REFERENCES users (id), created_at DATETIME NOT NULL)""",
    """CREATE TABLE IF NOT EXISTS stock_count_lines (
        id INTEGER NOT NULL PRIMARY KEY, count_id INTEGER NOT NULL REFERENCES stock_counts (id),
        item_id INTEGER NOT NULL REFERENCES inventory_items (id), expected_qty INTEGER NOT NULL,
        counted_qty INTEGER NOT NULL CHECK (counted_qty >= 0), variance_qty INTEGER NOT NULL, reason TEXT,
        CONSTRAINT uq_count_line UNIQUE (count_id, item_id))""",
    # ref_shortage_id has no foreign key: shortages arrive with the job costing phase and the ledger must not depend on them
    f"""CREATE TABLE IF NOT EXISTS stock_movements (
        id INTEGER NOT NULL PRIMARY KEY, item_id INTEGER NOT NULL REFERENCES inventory_items (id), moved_on DATE NOT NULL,
        type VARCHAR(20) NOT NULL CHECK (type IN ({_TYPES})), qty INTEGER NOT NULL CHECK (qty <> 0),
        unit_cost_paise INTEGER, total_cost_paise INTEGER,
        cost_status VARCHAR(8) NOT NULL CHECK (cost_status IN ('priced','unpriced')),
        ref_purchase_line_id INTEGER REFERENCES purchase_lines (id), ref_job_id INTEGER REFERENCES jobs (id),
        ref_session_id INTEGER REFERENCES opening_stock_sessions (id), ref_count_id INTEGER REFERENCES stock_counts (id),
        ref_shortage_id INTEGER,
        unit_cost_basis VARCHAR(15) CHECK (unit_cost_basis IS NULL OR unit_cost_basis IN ('average','owner_valuation')),
        reason TEXT, created_by INTEGER NOT NULL REFERENCES users (id), created_at DATETIME NOT NULL,
        CHECK ((cost_status = 'priced') = (total_cost_paise IS NOT NULL)),
        CHECK (total_cost_paise IS NULL OR (qty > 0) = (total_cost_paise >= 0) OR total_cost_paise = 0))""",
]

_FK_INDEXES = [("material_density_history", "material_id"), ("inventory_items", "material_id"),
               ("purchase_lines", "purchase_id"), ("purchase_lines", "item_id"), ("opening_stock_lines", "session_id"),
               ("opening_stock_lines", "item_id"), ("stock_count_lines", "count_id"), ("stock_count_lines", "item_id"),
               ("stock_movements", "item_id"), ("stock_movements", "moved_on"), ("stock_movements", "ref_job_id")]
INDEXES = [f"CREATE INDEX IF NOT EXISTS ix_{t}_{c} ON {t} ({c})" for t, c in _FK_INDEXES] + [
    # identical regular items share one row; every irregular offcut is its own item (never averaged with another)
    """CREATE UNIQUE INDEX IF NOT EXISTS uq_inventory_item_regular
       ON inventory_items (material_id, thickness_mm, length_in, width_in, kind) WHERE irregular = 0""",
]


def _append_only(table: str) -> list[str]:
    return [f"""CREATE TRIGGER IF NOT EXISTS trg_{table}_no_update BEFORE UPDATE ON {table}
                BEGIN SELECT RAISE(ABORT, '{table} is append-only'); END""",
            f"""CREATE TRIGGER IF NOT EXISTS trg_{table}_no_delete BEFORE DELETE ON {table}
                BEGIN SELECT RAISE(ABORT, '{table} is append-only'); END"""]


TRIGGERS = [
    *_append_only("stock_movements"), *_append_only("purchase_lines"), *_append_only("material_density_history"),
    *_append_only("stock_counts"), *_append_only("stock_count_lines"),
    # a finalized opening stock is read-only: the session row, and its lines
    """CREATE TRIGGER IF NOT EXISTS trg_opening_sessions_final_update BEFORE UPDATE ON opening_stock_sessions
       WHEN OLD.status = 'finalized' BEGIN SELECT RAISE(ABORT, 'a finalized opening stock cannot be changed'); END""",
    """CREATE TRIGGER IF NOT EXISTS trg_opening_sessions_final_delete BEFORE DELETE ON opening_stock_sessions
       WHEN OLD.status = 'finalized' BEGIN SELECT RAISE(ABORT, 'a finalized opening stock cannot be changed'); END""",
    """CREATE TRIGGER IF NOT EXISTS trg_opening_lines_final_insert BEFORE INSERT ON opening_stock_lines
       WHEN (SELECT status FROM opening_stock_sessions WHERE id = NEW.session_id) = 'finalized'
       BEGIN SELECT RAISE(ABORT, 'a finalized opening stock cannot be changed'); END""",
    """CREATE TRIGGER IF NOT EXISTS trg_opening_lines_final_update BEFORE UPDATE ON opening_stock_lines
       WHEN (SELECT status FROM opening_stock_sessions WHERE id = OLD.session_id) = 'finalized'
       BEGIN SELECT RAISE(ABORT, 'a finalized opening stock cannot be changed'); END""",
    """CREATE TRIGGER IF NOT EXISTS trg_opening_lines_final_delete BEFORE DELETE ON opening_stock_lines
       WHEN (SELECT status FROM opening_stock_sessions WHERE id = OLD.session_id) = 'finalized'
       BEGIN SELECT RAISE(ABORT, 'a finalized opening stock cannot be changed'); END""",
    # the stock ledger can never go below zero: the sum of an item's quantities is checked after every insert
    """CREATE TRIGGER IF NOT EXISTS trg_stock_movements_not_negative AFTER INSERT ON stock_movements
       WHEN (SELECT sum(qty) FROM stock_movements WHERE item_id = NEW.item_id) < 0
       BEGIN SELECT RAISE(ABORT, 'stock cannot go below zero'); END""",
]


def ensure_objects(execute) -> None:
    for sql in (*INDEXES, *TRIGGERS):
        execute(sql)


def apply(con) -> list[str]:
    for col in MATERIAL_COLUMNS:
        con.execute(f"ALTER TABLE materials ADD COLUMN {col}")
    for sql in TABLES:
        con.execute(sql)
    ensure_objects(con.execute)
    return []
