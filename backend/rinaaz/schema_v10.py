"""Schema step 9 -> 10: an estimate can be removed by mistake (soft: the row stays with who removed it and why).
Frozen SQL (same rule as the earlier steps)."""

ESTIMATE_COLUMNS = ["deleted_at DATETIME", "deleted_by INTEGER REFERENCES users (id)", "delete_reason TEXT"]


def ensure_objects(execute) -> None:
    """Nothing but columns in this step."""


def apply(con) -> list[str]:
    for col in ESTIMATE_COLUMNS:
        con.execute(f"ALTER TABLE estimates ADD COLUMN {col}")
    return []
