"""Schema step 8 -> 9 (spec C.7, RD-10, RD-11, phase 8): attachments (receipts and bill scans, stored INSIDE the database so
the existing backup covers them) and recurring expense templates (entries are created only by an explicit button).

Frozen SQL (same rule as the earlier steps)."""

MAX_ATTACHMENT_BYTES = 3 * 1024 * 1024
MIMES = ("application/pdf", "image/jpeg", "image/png")

TABLES = [
    f"""CREATE TABLE IF NOT EXISTS attachments (
        id INTEGER NOT NULL PRIMARY KEY, entity VARCHAR(8) NOT NULL CHECK (entity IN ('expense','purchase')),
        entity_id INTEGER NOT NULL, filename VARCHAR(120) NOT NULL,
        mime VARCHAR(20) NOT NULL CHECK (mime IN ('application/pdf','image/jpeg','image/png')), sha256 VARCHAR(64) NOT NULL,
        size_bytes INTEGER NOT NULL CHECK (size_bytes > 0 AND size_bytes <= {MAX_ATTACHMENT_BYTES}), data BLOB NOT NULL,
        created_by INTEGER NOT NULL REFERENCES users (id), created_at DATETIME NOT NULL, voided_at DATETIME, void_reason TEXT,
        voided_by INTEGER REFERENCES users (id))""",
    """CREATE TABLE IF NOT EXISTS recurring_expenses (
        id INTEGER NOT NULL PRIMARY KEY, category_id INTEGER NOT NULL REFERENCES expense_categories (id),
        description VARCHAR(200) NOT NULL, amount_paise INTEGER NOT NULL CHECK (amount_paise > 0),
        day_of_month INTEGER NOT NULL CHECK (day_of_month BETWEEN 1 AND 28), active BOOLEAN NOT NULL,
        created_by INTEGER NOT NULL REFERENCES users (id), created_at DATETIME NOT NULL)""",
]
INDEXES = [
    "CREATE INDEX IF NOT EXISTS ix_attachments_entity_id ON attachments (entity_id)",
    # one generated entry per template and month, even if the button is pressed twice or from two screens
    """CREATE UNIQUE INDEX IF NOT EXISTS uq_expense_recurring_month ON expenses (recurring_id, strftime('%Y-%m', expense_date))
       WHERE recurring_id IS NOT NULL""",
]
TRIGGERS = [
    # the bytes of a receipt never change (voiding is the only update)
    """CREATE TRIGGER IF NOT EXISTS trg_attachments_immutable BEFORE UPDATE ON attachments
       WHEN OLD.data IS NOT NEW.data OR OLD.sha256 IS NOT NEW.sha256 OR OLD.filename IS NOT NEW.filename OR OLD.entity IS NOT NEW.entity
         OR OLD.entity_id IS NOT NEW.entity_id OR OLD.mime IS NOT NEW.mime
       BEGIN SELECT RAISE(ABORT, 'an attachment cannot be changed, only removed'); END""",
    """CREATE TRIGGER IF NOT EXISTS trg_attachments_no_delete BEFORE DELETE ON attachments
       BEGIN SELECT RAISE(ABORT, 'an attachment cannot be deleted, only removed'); END""",
]


def ensure_objects(execute) -> None:
    for sql in (*INDEXES, *TRIGGERS):
        execute(sql)


def apply(con) -> list[str]:
    for sql in TABLES:
        con.execute(sql)
    ensure_objects(con.execute)
    return []
