"""Schema step 7 -> 8 (spec C.5a-C.5c, D.4, phase 6): stock shortages and their resolutions, job material closeouts,
offcut records and their valuation events, leftover classifications, scrap movements.

Frozen SQL (same rule as the earlier steps). Everything that records a fact is append-only; the only table that may change
is a closeout, and only while it is `provisional` (a final closeout is frozen by a trigger: final figures are never
restated)."""

TABLES = [
    """CREATE TABLE IF NOT EXISTS stock_shortages (
        id INTEGER NOT NULL PRIMARY KEY, item_id INTEGER NOT NULL REFERENCES inventory_items (id),
        job_id INTEGER NOT NULL REFERENCES jobs (id), issued_on DATE NOT NULL,
        attempted_qty INTEGER NOT NULL CHECK (attempted_qty > 0), covered_qty INTEGER NOT NULL CHECK (covered_qty >= 0),
        shortage_qty INTEGER NOT NULL CHECK (shortage_qty > 0), note TEXT,
        recorded_by INTEGER NOT NULL REFERENCES users (id), recorded_at DATETIME NOT NULL,
        CHECK (attempted_qty = covered_qty + shortage_qty))""",
    """CREATE TABLE IF NOT EXISTS stock_shortage_resolutions (
        id INTEGER NOT NULL PRIMARY KEY, shortage_id INTEGER NOT NULL REFERENCES stock_shortages (id),
        action VARCHAR(16) NOT NULL CHECK (action IN ('stock_found','owner_valuation','no_cost_material','entry_error','reversal')),
        qty INTEGER NOT NULL CHECK (qty > 0), unit_cost_paise INTEGER CHECK (unit_cost_paise IS NULL OR unit_cost_paise >= 0),
        valuation_basis TEXT, reason TEXT NOT NULL, resulting_movement_ids JSON,
        reverses_resolution_id INTEGER REFERENCES stock_shortage_resolutions (id),
        resolved_by INTEGER NOT NULL REFERENCES users (id), resolved_at DATETIME NOT NULL)""",
    """CREATE TABLE IF NOT EXISTS job_material_closeouts (
        id INTEGER NOT NULL PRIMARY KEY, job_id INTEGER NOT NULL UNIQUE REFERENCES jobs (id),
        issued_weight_kg VARCHAR NOT NULL, finished_weight_kg VARCHAR NOT NULL, offcut_weight_kg VARCHAR NOT NULL,
        scrap_weight_kg VARCHAR NOT NULL, unaccounted_kg VARCHAR NOT NULL, issued_cost_paise INTEGER NOT NULL,
        offcut_value_paise INTEGER NOT NULL, material_cost_paise INTEGER NOT NULL, unvalued_qty INTEGER NOT NULL,
        status VARCHAR(11) NOT NULL CHECK (status IN ('provisional','final')), provisional_reasons JSON,
        needs_review BOOLEAN NOT NULL, closed_by INTEGER NOT NULL REFERENCES users (id), closed_at DATETIME NOT NULL)""",
    """CREATE TABLE IF NOT EXISTS offcut_records (
        id INTEGER NOT NULL PRIMARY KEY, item_id INTEGER NOT NULL REFERENCES inventory_items (id),
        offcut_movement_id INTEGER NOT NULL REFERENCES stock_movements (id),
        origin_job_id INTEGER NOT NULL REFERENCES jobs (id), origin_closeout_id INTEGER REFERENCES job_material_closeouts (id),
        origin_item_id INTEGER NOT NULL REFERENCES inventory_items (id), length_in VARCHAR NOT NULL, width_in VARCHAR NOT NULL,
        irregular BOOLEAN NOT NULL, weight_calc_kg VARCHAR, density_used VARCHAR NOT NULL, weight_measured_kg VARCHAR,
        weight_basis VARCHAR(10) NOT NULL CHECK (weight_basis IN ('calculated','measured')), measurement_note TEXT,
        issued_cost_paise INTEGER NOT NULL, issued_weight_kg VARCHAR NOT NULL,
        allocation_basis VARCHAR(12) NOT NULL CHECK (allocation_basis IN ('weight_share')),
        allocated_cost_paise INTEGER NOT NULL CHECK (allocated_cost_paise >= 0),
        valuation_status VARCHAR(11) NOT NULL CHECK (valuation_status IN ('final','provisional')), provisional_reason TEXT,
        recorded_by INTEGER NOT NULL REFERENCES users (id), recorded_at DATETIME NOT NULL)""",
    """CREATE TABLE IF NOT EXISTS offcut_valuation_events (
        id INTEGER NOT NULL PRIMARY KEY, offcut_id INTEGER NOT NULL REFERENCES offcut_records (id),
        item_id INTEGER NOT NULL REFERENCES inventory_items (id), old_weight_kg VARCHAR, new_weight_kg VARCHAR NOT NULL,
        old_value_paise INTEGER NOT NULL, new_value_paise INTEGER NOT NULL, delta_paise INTEGER NOT NULL, reason TEXT NOT NULL,
        user_id INTEGER NOT NULL REFERENCES users (id), at DATETIME NOT NULL)""",
    """CREATE TABLE IF NOT EXISTS scrap_movements (
        id INTEGER NOT NULL PRIMARY KEY, moved_on DATE NOT NULL, kg VARCHAR NOT NULL,
        source VARCHAR(11) NOT NULL CHECK (source IN ('job_closeout','general','reclass')),
        job_id INTEGER REFERENCES jobs (id), created_by INTEGER NOT NULL REFERENCES users (id), created_at DATETIME NOT NULL)""",
    """CREATE TABLE IF NOT EXISTS leftover_classifications (
        id INTEGER NOT NULL PRIMARY KEY, closeout_id INTEGER NOT NULL REFERENCES job_material_closeouts (id),
        job_id INTEGER NOT NULL REFERENCES jobs (id), offcut_record_id INTEGER REFERENCES offcut_records (id),
        scrap_movement_id INTEGER REFERENCES scrap_movements (id), kind_before VARCHAR(6), kind_after VARCHAR(6) NOT NULL
        CHECK (kind_after IN ('offcut','scrap')), weight_kg VARCHAR NOT NULL, initial BOOLEAN NOT NULL, reason TEXT,
        user_id INTEGER NOT NULL REFERENCES users (id), role_at_time VARCHAR(16) NOT NULL, at DATETIME NOT NULL)""",
]
_FK_INDEXES = [("stock_shortages", "item_id"), ("stock_shortages", "job_id"), ("stock_shortage_resolutions", "shortage_id"),
               ("offcut_records", "item_id"), ("offcut_records", "origin_job_id"), ("offcut_valuation_events", "offcut_id"),
               ("offcut_valuation_events", "item_id"), ("scrap_movements", "job_id"), ("leftover_classifications", "closeout_id")]
INDEXES = [f"CREATE INDEX IF NOT EXISTS ix_{t}_{c} ON {t} ({c})" for t, c in _FK_INDEXES]


def _append_only(table: str) -> list[str]:
    return [f"""CREATE TRIGGER IF NOT EXISTS trg_{table}_no_update BEFORE UPDATE ON {table}
                BEGIN SELECT RAISE(ABORT, '{table} is append-only'); END""",
            f"""CREATE TRIGGER IF NOT EXISTS trg_{table}_no_delete BEFORE DELETE ON {table}
                BEGIN SELECT RAISE(ABORT, '{table} is append-only'); END"""]


TRIGGERS = [
    *[t for name in ("stock_shortages", "stock_shortage_resolutions", "offcut_records", "offcut_valuation_events",
                     "scrap_movements", "leftover_classifications") for t in _append_only(name)],
    # a closeout may be recalculated while provisional; once final it is frozen, and it is never deleted
    """CREATE TRIGGER IF NOT EXISTS trg_closeouts_final BEFORE UPDATE ON job_material_closeouts
       WHEN OLD.status = 'final' BEGIN SELECT RAISE(ABORT, 'a final closeout cannot be changed'); END""",
    """CREATE TRIGGER IF NOT EXISTS trg_closeouts_no_delete BEFORE DELETE ON job_material_closeouts
       BEGIN SELECT RAISE(ABORT, 'a closeout cannot be deleted'); END""",
    # an offcut's item must be made of the material and thickness that was issued (spec C.5a)
    """CREATE TRIGGER IF NOT EXISTS trg_offcut_same_material BEFORE INSERT ON offcut_records
       WHEN (SELECT material_id || '/' || thickness_mm FROM inventory_items WHERE id = NEW.item_id)
         IS NOT (SELECT material_id || '/' || thickness_mm FROM inventory_items WHERE id = NEW.origin_item_id)
       BEGIN SELECT RAISE(ABORT, 'an offcut must be the material and thickness that was issued'); END""",
]


def ensure_objects(execute) -> None:
    for sql in (*INDEXES, *TRIGGERS):
        execute(sql)


def apply(con) -> list[str]:
    for sql in TABLES:
        con.execute(sql)
    ensure_objects(con.execute)
    return []
