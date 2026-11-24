"""Schema step 5 -> 6 (spec C.6-C.9, phase 4): suppliers and their bills, supplier payments and advances, expenses
with their revision history, workers and the salary ledger, owner drawings.

Frozen SQL, never generated from the models (same rule as schema_v5). Everything here is NEW tables, so no existing row
is touched. `ensure_objects` (indexes + triggers) also runs on a fresh database after `create_all`.
Anti-double-counting (spec C.8 S1): an expense can only use an `ordinary` category - the two payroll categories exist
as report headings only and are fed by the salary ledger."""

VOID = "voided_at DATETIME, void_reason TEXT, voided_by INTEGER REFERENCES users (id)"

TABLES = [
    f"""CREATE TABLE IF NOT EXISTS suppliers (
        id INTEGER NOT NULL PRIMARY KEY, name VARCHAR(120) NOT NULL, name_key VARCHAR(120) NOT NULL UNIQUE,
        phone VARCHAR(32), place VARCHAR(80), notes TEXT, active BOOLEAN NOT NULL,
        created_by INTEGER REFERENCES users (id), created_at DATETIME NOT NULL)""",
    # A bill header. Lines and stock arrive with the inventory phase; until then bill_total is the invoiced total.
    f"""CREATE TABLE IF NOT EXISTS purchases (
        id INTEGER NOT NULL PRIMARY KEY, supplier_id INTEGER NOT NULL REFERENCES suppliers (id),
        invoice_no VARCHAR(60) NOT NULL, purchase_date DATE NOT NULL, received_on DATE, due_date DATE,
        additional_charges_paise INTEGER NOT NULL CHECK (additional_charges_paise >= 0), charges_note TEXT,
        bill_total_paise INTEGER NOT NULL CHECK (bill_total_paise > 0), notes TEXT,
        created_by INTEGER NOT NULL REFERENCES users (id), created_at DATETIME NOT NULL, {VOID})""",
    f"""CREATE TABLE IF NOT EXISTS supplier_payments (
        id INTEGER NOT NULL PRIMARY KEY, purchase_id INTEGER NOT NULL REFERENCES purchases (id), paid_on DATE NOT NULL,
        amount_paise INTEGER NOT NULL CHECK (amount_paise > 0), mode_id INTEGER REFERENCES payment_modes (id),
        reference VARCHAR(80), note TEXT, created_by INTEGER NOT NULL REFERENCES users (id),
        created_at DATETIME NOT NULL, {VOID})""",
    f"""CREATE TABLE IF NOT EXISTS supplier_advances (
        id INTEGER NOT NULL PRIMARY KEY, supplier_id INTEGER NOT NULL REFERENCES suppliers (id), paid_on DATE NOT NULL,
        amount_paise INTEGER NOT NULL CHECK (amount_paise > 0), mode_id INTEGER REFERENCES payment_modes (id),
        reference VARCHAR(80), note TEXT, created_by INTEGER NOT NULL REFERENCES users (id),
        created_at DATETIME NOT NULL, {VOID})""",
    f"""CREATE TABLE IF NOT EXISTS supplier_advance_allocations (
        id INTEGER NOT NULL PRIMARY KEY, advance_id INTEGER NOT NULL REFERENCES supplier_advances (id),
        purchase_id INTEGER NOT NULL REFERENCES purchases (id), amount_paise INTEGER NOT NULL CHECK (amount_paise > 0),
        allocated_on DATE NOT NULL, note TEXT, created_by INTEGER NOT NULL REFERENCES users (id),
        created_at DATETIME NOT NULL, {VOID})""",
    """CREATE TABLE IF NOT EXISTS expense_categories (
        id INTEGER NOT NULL PRIMARY KEY, name VARCHAR(60) NOT NULL UNIQUE,
        kind VARCHAR(8) NOT NULL CHECK (kind IN ('ordinary','payroll')), active BOOLEAN NOT NULL,
        sort INTEGER NOT NULL, is_system BOOLEAN NOT NULL)""",
    f"""CREATE TABLE IF NOT EXISTS expenses (
        id INTEGER NOT NULL PRIMARY KEY, expense_date DATE NOT NULL,
        category_id INTEGER NOT NULL REFERENCES expense_categories (id), description VARCHAR(200) NOT NULL,
        amount_paise INTEGER NOT NULL CHECK (amount_paise > 0), vendor VARCHAR(120),
        supplier_id INTEGER REFERENCES suppliers (id), due_date DATE, job_id INTEGER REFERENCES jobs (id),
        recurring_id INTEGER, version INTEGER NOT NULL, created_by INTEGER NOT NULL REFERENCES users (id),
        created_at DATETIME NOT NULL, updated_by INTEGER REFERENCES users (id), updated_at DATETIME, {VOID})""",
    """CREATE TABLE IF NOT EXISTS expense_revisions (
        id INTEGER NOT NULL PRIMARY KEY, expense_id INTEGER NOT NULL REFERENCES expenses (id),
        revision_no INTEGER NOT NULL, before JSON, after JSON NOT NULL, edited_by INTEGER NOT NULL REFERENCES users (id),
        edited_at DATETIME NOT NULL, reason TEXT, CONSTRAINT uq_expense_revision UNIQUE (expense_id, revision_no))""",
    f"""CREATE TABLE IF NOT EXISTS expense_payments (
        id INTEGER NOT NULL PRIMARY KEY, expense_id INTEGER NOT NULL REFERENCES expenses (id), paid_on DATE NOT NULL,
        amount_paise INTEGER NOT NULL CHECK (amount_paise > 0), mode_id INTEGER REFERENCES payment_modes (id),
        reference VARCHAR(80), created_by INTEGER NOT NULL REFERENCES users (id), created_at DATETIME NOT NULL, {VOID})""",
    # Employees (not logins). No column anywhere links these tables to `expenses` (spec C.8 S2).
    """CREATE TABLE IF NOT EXISTS workers (
        id INTEGER NOT NULL PRIMARY KEY, name VARCHAR(120) NOT NULL, phone VARCHAR(32), joined_on DATE NOT NULL,
        left_on DATE, active BOOLEAN NOT NULL, user_id INTEGER REFERENCES users (id),
        created_by INTEGER NOT NULL REFERENCES users (id), created_at DATETIME NOT NULL)""",
    """CREATE TABLE IF NOT EXISTS salary_history (
        id INTEGER NOT NULL PRIMARY KEY, worker_id INTEGER NOT NULL REFERENCES workers (id),
        effective_from DATE NOT NULL, monthly_paise INTEGER NOT NULL CHECK (monthly_paise >= 0),
        set_by INTEGER NOT NULL REFERENCES users (id), set_at DATETIME NOT NULL,
        CONSTRAINT uq_salary_history UNIQUE (worker_id, effective_from))""",
    """CREATE TABLE IF NOT EXISTS salary_periods (
        id INTEGER NOT NULL PRIMARY KEY, worker_id INTEGER NOT NULL REFERENCES workers (id),
        period VARCHAR(7) NOT NULL, base_paise INTEGER NOT NULL CHECK (base_paise >= 0),
        status VARCHAR(8) NOT NULL CHECK (status IN ('open','closed')), created_by INTEGER NOT NULL REFERENCES users (id),
        created_at DATETIME NOT NULL, closed_at DATETIME, closed_by INTEGER REFERENCES users (id),
        CONSTRAINT uq_salary_period UNIQUE (worker_id, period))""",
    f"""CREATE TABLE IF NOT EXISTS salary_adjustments (
        id INTEGER NOT NULL PRIMARY KEY, period_id INTEGER NOT NULL REFERENCES salary_periods (id),
        kind VARCHAR(10) NOT NULL CHECK (kind IN ('bonus','incentive','deduction')),
        amount_paise INTEGER NOT NULL CHECK (amount_paise > 0), reason TEXT NOT NULL,
        created_by INTEGER NOT NULL REFERENCES users (id), created_at DATETIME NOT NULL, {VOID})""",
    f"""CREATE TABLE IF NOT EXISTS worker_advances (
        id INTEGER NOT NULL PRIMARY KEY, worker_id INTEGER NOT NULL REFERENCES workers (id), given_on DATE NOT NULL,
        amount_paise INTEGER NOT NULL CHECK (amount_paise > 0), mode_id INTEGER REFERENCES payment_modes (id),
        reference VARCHAR(80), note TEXT, created_by INTEGER NOT NULL REFERENCES users (id),
        created_at DATETIME NOT NULL, {VOID})""",
    f"""CREATE TABLE IF NOT EXISTS advance_recoveries (
        id INTEGER NOT NULL PRIMARY KEY, worker_id INTEGER NOT NULL REFERENCES workers (id),
        period_id INTEGER NOT NULL REFERENCES salary_periods (id), amount_paise INTEGER NOT NULL CHECK (amount_paise > 0),
        note TEXT, created_by INTEGER NOT NULL REFERENCES users (id), created_at DATETIME NOT NULL, {VOID})""",
    f"""CREATE TABLE IF NOT EXISTS salary_payments (
        id INTEGER NOT NULL PRIMARY KEY, period_id INTEGER NOT NULL REFERENCES salary_periods (id), paid_on DATE NOT NULL,
        amount_paise INTEGER NOT NULL CHECK (amount_paise > 0), mode_id INTEGER REFERENCES payment_modes (id),
        reference VARCHAR(80), created_by INTEGER NOT NULL REFERENCES users (id), created_at DATETIME NOT NULL, {VOID})""",
    f"""CREATE TABLE IF NOT EXISTS owner_drawings (
        id INTEGER NOT NULL PRIMARY KEY, drawn_on DATE NOT NULL, amount_paise INTEGER NOT NULL CHECK (amount_paise > 0),
        mode_id INTEGER REFERENCES payment_modes (id), note TEXT, created_by INTEGER NOT NULL REFERENCES users (id),
        created_at DATETIME NOT NULL, {VOID})""",
]

# (table, column) pairs that SQLAlchemy indexes (`index=True`) - the names must match what create_all makes.
_FK_INDEXES = [("purchases", "supplier_id"), ("supplier_payments", "purchase_id"), ("supplier_advances", "supplier_id"),
               ("supplier_advance_allocations", "advance_id"), ("supplier_advance_allocations", "purchase_id"),
               ("expenses", "expense_date"), ("expenses", "category_id"), ("expenses", "job_id"),
               ("expense_revisions", "expense_id"), ("expense_payments", "expense_id"),
               ("salary_history", "worker_id"), ("salary_periods", "worker_id"), ("salary_adjustments", "period_id"),
               ("worker_advances", "worker_id"), ("advance_recoveries", "worker_id"),
               ("advance_recoveries", "period_id"), ("salary_payments", "period_id")]
INDEXES = [f"CREATE INDEX IF NOT EXISTS ix_{t}_{c} ON {t} ({c})" for t, c in _FK_INDEXES] + [
    # a voided bill frees its invoice number, so a corrected bill can be entered again
    """CREATE UNIQUE INDEX IF NOT EXISTS uq_purchase_invoice_live ON purchases (supplier_id, invoice_no COLLATE NOCASE)
       WHERE voided_at IS NULL""",
]


def _append_only(table: str) -> list[str]:
    return [f"""CREATE TRIGGER IF NOT EXISTS trg_{table}_no_update BEFORE UPDATE ON {table}
                BEGIN SELECT RAISE(ABORT, '{table} is append-only'); END""",
            f"""CREATE TRIGGER IF NOT EXISTS trg_{table}_no_delete BEFORE DELETE ON {table}
                BEGIN SELECT RAISE(ABORT, '{table} is append-only'); END"""]


TRIGGERS = [
    *_append_only("expense_revisions"), *_append_only("salary_history"),
    # S1: an ordinary expense cannot use a payroll category (a CHECK cannot look at another table)
    """CREATE TRIGGER IF NOT EXISTS trg_expenses_ordinary_ins BEFORE INSERT ON expenses
       WHEN (SELECT kind FROM expense_categories WHERE id = NEW.category_id) IS NOT 'ordinary'
       BEGIN SELECT RAISE(ABORT, 'an expense must use an ordinary category (salary and bonus come from the salary ledger)'); END""",
    """CREATE TRIGGER IF NOT EXISTS trg_expenses_ordinary_upd BEFORE UPDATE OF category_id ON expenses
       WHEN (SELECT kind FROM expense_categories WHERE id = NEW.category_id) IS NOT 'ordinary'
       BEGIN SELECT RAISE(ABORT, 'an expense must use an ordinary category (salary and bonus come from the salary ledger)'); END""",
    # a category never changes kind, and the built-in rows are never deleted
    """CREATE TRIGGER IF NOT EXISTS trg_expense_categories_kind BEFORE UPDATE OF kind ON expense_categories
       WHEN OLD.kind IS NOT NEW.kind BEGIN SELECT RAISE(ABORT, 'a category never changes kind'); END""",
    """CREATE TRIGGER IF NOT EXISTS trg_expense_categories_system BEFORE DELETE ON expense_categories
       WHEN OLD.is_system = 1 BEGIN SELECT RAISE(ABORT, 'built-in categories are never deleted'); END""",
]

ORDINARY_CATEGORIES = ["Electricity", "Water", "Machine maintenance", "Machine repairs", "Rent", "Transport", "Delivery",
                       "Fuel", "Nozzles", "Oils", "Lubricants", "Consumables", "Tea and food",
                       "Small workshop purchases", "Internet", "Phone bills", "Miscellaneous"]
PAYROLL_CATEGORIES = ["Salaries", "Bonuses"]


def ensure_objects(execute) -> None:
    """Indexes and triggers (idempotent). `execute` runs one SQL statement."""
    for sql in (*INDEXES, *TRIGGERS):
        execute(sql)


def seed_categories(execute) -> None:
    """The 19 built-in categories (17 ordinary, 2 reserved for payroll), only into an EMPTY table: this also runs at every
    startup, and a category the owner renamed or switched off must never come back as a second copy."""
    if execute("SELECT count(*) FROM expense_categories").fetchone()[0]:
        return
    rows = [(n, "ordinary") for n in ORDINARY_CATEGORIES] + [(n, "payroll") for n in PAYROLL_CATEGORIES]
    for sort, (name, kind) in enumerate(rows, 1):
        execute("INSERT INTO expense_categories (name, kind, active, sort, is_system) VALUES (?, ?, 1, ?, 1)",
                (name, kind, sort))


def apply(con) -> list[str]:
    for sql in TABLES:
        con.execute(sql)
    ensure_objects(con.execute)
    seed_categories(con.execute)
    return []
