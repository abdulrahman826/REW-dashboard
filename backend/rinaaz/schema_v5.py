"""Schema step 4 -> 5 (spec C.3, C.4, F.2): order lifecycle, payment history, refunds and forfeitures.

Frozen SQL, never generated from the models, so this step keeps producing the same shape after the models change.
`apply` runs inside the migration runner's transaction (no executescript: it would commit). `TRIGGERS` and
`INDEXES` are also run on a fresh database after `create_all`, so a new database and a migrated one end up the same."""
import json
import sqlite3

JOB_COLUMNS = [
    "status VARCHAR NOT NULL DEFAULT 'legacy' CHECK (status IN ('legacy','pending','in_progress','completed','cancelled'))",
    "confirmed_at DATETIME", "confirmed_by INTEGER REFERENCES users (id)", "started_at DATETIME",
    "completed_at DATETIME", "completed_by INTEGER REFERENCES users (id)", "cancelled_at DATETIME",
    "cancelled_by INTEGER REFERENCES users (id)", "cancel_reason TEXT", "estimate_snapshot JSON",
    "est_amount_paise INTEGER", "final_weight_kg VARCHAR", "final_price_per_kg VARCHAR",
    "bill_adjustment_paise INTEGER", "bill_note TEXT", "bill_finalized_at DATETIME",
    "dim_v INTEGER NOT NULL DEFAULT 1",
]
PAYMENT_COLUMNS = [
    "reference VARCHAR(80)",
    "purpose VARCHAR(8) NOT NULL DEFAULT 'part' CHECK (purpose IN ('advance','part','final','credit'))",
    "orig_amount_paise INTEGER", "orig_job_id INTEGER REFERENCES jobs (id)",
    "orig_source VARCHAR(20) CHECK (orig_source IN ('insert','audit_backfill','migration_current'))",
]
TABLES = [
    """CREATE TABLE IF NOT EXISTS job_events (
        id INTEGER NOT NULL PRIMARY KEY, job_id INTEGER NOT NULL REFERENCES jobs (id), at DATETIME NOT NULL,
        user_id INTEGER REFERENCES users (id),
        kind VARCHAR(16) NOT NULL CHECK (kind IN ('confirmed','status','bill_changed','spec_change','note','cancelled')),
        from_status VARCHAR(16), to_status VARCHAR(16), details JSON)""",
    """CREATE TABLE IF NOT EXISTS payment_adjustments (
        id INTEGER NOT NULL PRIMARY KEY, payment_id INTEGER NOT NULL REFERENCES payments (id), seq INTEGER NOT NULL,
        kind VARCHAR(32) NOT NULL CHECK (kind IN ('apply_credit','detach_order_deleted','detach_order_cancelled',
            'trim_overpaid','split_reduce','legacy_from_audit')),
        before_amount_paise INTEGER NOT NULL, before_job_id INTEGER REFERENCES jobs (id),
        after_amount_paise INTEGER NOT NULL, after_job_id INTEGER REFERENCES jobs (id),
        counterpart_payment_id INTEGER REFERENCES payments (id), reason TEXT NOT NULL, at DATETIME NOT NULL,
        user_id INTEGER REFERENCES users (id), audit_id INTEGER REFERENCES audit_log (id),
        CONSTRAINT uq_adjustment_seq UNIQUE (payment_id, seq))""",
    """CREATE TABLE IF NOT EXISTS customer_refunds (
        id INTEGER NOT NULL PRIMARY KEY, customer_id INTEGER NOT NULL REFERENCES customers (id),
        origin_job_id INTEGER REFERENCES jobs (id), refunded_on DATE NOT NULL,
        amount_paise INTEGER NOT NULL CHECK (amount_paise > 0), mode_id INTEGER REFERENCES payment_modes (id),
        reference VARCHAR(80), reason TEXT NOT NULL, created_by INTEGER NOT NULL REFERENCES users (id),
        created_at DATETIME NOT NULL, voided_at DATETIME, void_reason TEXT, voided_by INTEGER REFERENCES users (id))""",
    """CREATE TABLE IF NOT EXISTS credit_forfeitures (
        id INTEGER NOT NULL PRIMARY KEY, customer_id INTEGER NOT NULL REFERENCES customers (id),
        origin_job_id INTEGER REFERENCES jobs (id), decided_on DATE NOT NULL,
        amount_paise INTEGER NOT NULL CHECK (amount_paise > 0), reason TEXT NOT NULL,
        decided_by INTEGER NOT NULL REFERENCES users (id), created_at DATETIME NOT NULL, voided_at DATETIME,
        void_reason TEXT, voided_by INTEGER REFERENCES users (id))""",
]
# Legacy orders are exempt: before this step the same estimate could be converted twice, and the upgrade must not fail on that.
INDEXES = [
    "CREATE INDEX IF NOT EXISTS ix_job_events_job_id ON job_events (job_id)",
    "CREATE INDEX IF NOT EXISTS ix_payment_adjustments_payment_id ON payment_adjustments (payment_id)",
    "CREATE INDEX IF NOT EXISTS ix_customer_refunds_customer_id ON customer_refunds (customer_id)",
    "CREATE INDEX IF NOT EXISTS ix_credit_forfeitures_customer_id ON credit_forfeitures (customer_id)",
    """CREATE UNIQUE INDEX IF NOT EXISTS uq_job_estimate_live ON jobs (estimate_id)
       WHERE estimate_id IS NOT NULL AND deleted_at IS NULL AND status NOT IN ('cancelled','legacy')""",
]


def _append_only(table: str) -> list[str]:
    return [f"""CREATE TRIGGER IF NOT EXISTS trg_{table}_no_update BEFORE UPDATE ON {table}
                BEGIN SELECT RAISE(ABORT, '{table} is append-only'); END""",
            f"""CREATE TRIGGER IF NOT EXISTS trg_{table}_no_delete BEFORE DELETE ON {table}
                BEGIN SELECT RAISE(ABORT, '{table} is append-only'); END"""]


TRIGGERS = [
    *_append_only("job_events"), *_append_only("payment_adjustments"),
    # A payment's amount or order may change only together with an adjustment row that describes exactly that change
    # (the newest one for the payment: its "before" is the current value and its "after" is the new value).
    """CREATE TRIGGER IF NOT EXISTS trg_payments_guard BEFORE UPDATE OF amount_paise, job_id ON payments
       WHEN OLD.amount_paise IS NOT NEW.amount_paise OR OLD.job_id IS NOT NEW.job_id
       BEGIN
         SELECT RAISE(ABORT, 'payment changed without an adjustment record')
         WHERE NOT EXISTS (SELECT 1 FROM payment_adjustments a WHERE a.payment_id = OLD.id
             AND a.seq = (SELECT max(seq) FROM payment_adjustments WHERE payment_id = OLD.id)
             AND a.before_amount_paise = OLD.amount_paise AND a.before_job_id IS OLD.job_id
             AND a.after_amount_paise = NEW.amount_paise AND a.after_job_id IS NEW.job_id);
       END""",
    # The original values are written once (by the insert, or by the back-fill below) and never change.
    """CREATE TRIGGER IF NOT EXISTS trg_payments_orig_frozen
       BEFORE UPDATE OF orig_amount_paise, orig_job_id, orig_source ON payments
       WHEN OLD.orig_source IS NOT NULL AND (OLD.orig_amount_paise IS NOT NEW.orig_amount_paise
            OR OLD.orig_job_id IS NOT NEW.orig_job_id OR OLD.orig_source IS NOT NEW.orig_source)
       BEGIN SELECT RAISE(ABORT, 'original payment values are immutable'); END""",
    """CREATE TRIGGER IF NOT EXISTS trg_payments_orig_fill AFTER INSERT ON payments WHEN NEW.orig_source IS NULL
       BEGIN UPDATE payments SET orig_amount_paise = NEW.amount_paise, orig_job_id = NEW.job_id,
             orig_source = 'insert' WHERE id = NEW.id; END""",
]
NEW_MODES = ["UPI", "Bank transfer", "NEFT/IMPS/RTGS", "Cheque", "Other"]


def ensure_objects(execute) -> None:
    """Indexes and triggers (idempotent). `execute` runs one SQL statement."""
    for sql in (*INDEXES, *TRIGGERS):
        execute(sql)


def backfill_payments(con: sqlite3.Connection) -> list[str]:
    """orig_* for every existing payment, plus legacy_from_audit adjustments where the audit log shows changes.
    A payment whose history the audit log cannot establish takes its current values (migration_current) and is listed."""
    notes, unresolved = [], []
    for pid, amount, job_id in con.execute("SELECT id, amount_paise, job_id FROM payments ORDER BY id").fetchall():
        built = _rebuild(con, pid, amount, job_id)
        if built is None:
            con.execute("UPDATE payments SET orig_amount_paise=?, orig_job_id=?, orig_source='migration_current' "
                        "WHERE id=?", (amount, job_id, pid))
            unresolved.append(pid)
            continue
        (o_amount, o_job), chain = built
        con.execute("UPDATE payments SET orig_amount_paise=?, orig_job_id=?, orig_source='audit_backfill' WHERE id=?",
                    (o_amount, o_job, pid))
        for seq, (old, new, at, uid, audit_id) in enumerate(chain, 1):
            con.execute("INSERT INTO payment_adjustments (payment_id, seq, kind, before_amount_paise, before_job_id, "
                        "after_amount_paise, after_job_id, reason, at, user_id, audit_id) "
                        "VALUES (?, ?, 'legacy_from_audit', ?, ?, ?, ?, ?, ?, ?, ?)",
                        (pid, seq, old[0], old[1], new[0], new[1],
                         f"reconstructed from audit entry {audit_id}", at, uid, audit_id))
    if unresolved:
        notes.append(f"note: {len(unresolved)} payment(s) have no complete audit history and keep their current values "
                     f"as the original (migration_current): ids {unresolved[:20]}{'...' if len(unresolved) > 20 else ''}")
    return notes


def _rebuild(con: sqlite3.Connection, pid: int, amount: int, job_id):
    rows = con.execute("SELECT id, at, user_id, action, before, after FROM audit_log WHERE entity='payment' "
                       "AND entity_id=? ORDER BY id", (pid,)).fetchall()
    if not rows or rows[0][3] != "create" or not rows[0][5]:
        return None
    first = json.loads(rows[0][5])
    start = cur = (first["amount_paise"], first["job_id"])
    chain = []
    for audit_id, at, uid, action, before, after in rows[1:]:
        if action not in ("update", "detach") or not before or not after:
            continue                                        # void and anything else never move amount or order
        b, a = json.loads(before), json.loads(after)
        old, new = (b["amount_paise"], b["job_id"]), (a["amount_paise"], a["job_id"])
        if old == new:
            continue
        if old != cur:
            return None
        chain.append((old, new, at, uid, audit_id))
        cur = new
    return (start, chain) if cur == (amount, job_id) else None


def apply(con: sqlite3.Connection) -> list[str]:
    for col in JOB_COLUMNS:
        con.execute(f"ALTER TABLE jobs ADD COLUMN {col}")
    for col in PAYMENT_COLUMNS:
        con.execute(f"ALTER TABLE payments ADD COLUMN {col}")
    for sql in TABLES:
        con.execute(sql)
    notes = backfill_payments(con)                          # before the frozen/guard triggers exist
    ensure_objects(con.execute)
    for name in NEW_MODES:
        con.execute("INSERT INTO payment_modes (name, active) SELECT ?, 1 WHERE NOT EXISTS "
                    "(SELECT 1 FROM payment_modes WHERE name = ? COLLATE NOCASE)", (name, name))
    return notes
