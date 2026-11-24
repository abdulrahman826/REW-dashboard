"""Ordered, idempotent schema migrations (spec F.1).

Each step is plain SQL on a sqlite3 connection and runs in ONE transaction together with the version bump, so a
failure leaves the database exactly as it was. Steps never run on the live file: `backup.staged_replace` runs them on a
staged copy (spec F.1a). DDL here is frozen text, never generated from the current models, so an old step keeps
producing the old shape after the models change.

Also here: the row counts and legacy report totals that every migration, restore and new backup is checked against."""
import sqlite3
from dataclasses import dataclass, field
from datetime import datetime, timezone
from decimal import Decimal
from typing import Callable

from rinaaz import db, schema_v5, schema_v6, schema_v7, schema_v8, schema_v9, schema_v10


class MigrationError(Exception):
    """A step failed and was rolled back; `step` names it."""

    def __init__(self, step: str, cause: Exception):
        self.step = step
        super().__init__(f"migration step '{step}' failed and was rolled back ({type(cause).__name__}: {cause})")


@dataclass(frozen=True)
class Step:
    from_version: int
    to_version: int
    name: str
    apply: Callable[[sqlite3.Connection], list[str] | None]    # may return notes for the migration report
    adds_rows: dict = field(default_factory=dict)   # {table: most rows the step may ADD to an existing table (seeds)}


def _v3_idempotency_keys(con: sqlite3.Connection) -> None:
    con.execute("""CREATE TABLE IF NOT EXISTS idempotency_keys (
        key VARCHAR(200) NOT NULL PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users (id),
        method_path VARCHAR(200) NOT NULL, request_hash VARCHAR(64) NOT NULL, response_status INTEGER NOT NULL,
        response_json TEXT NOT NULL, created_at FLOAT NOT NULL)""")


def _v4_schema_migrations(con: sqlite3.Connection) -> None:
    con.execute("""CREATE TABLE IF NOT EXISTS schema_migrations (
        version INTEGER NOT NULL PRIMARY KEY, name VARCHAR(120) NOT NULL, applied_at VARCHAR(32) NOT NULL,
        pre_backup VARCHAR(200))""")


STEPS: list[Step] = [
    Step(2, 3, "add idempotency_keys", _v3_idempotency_keys),
    Step(3, 4, "add schema_migrations (no data change)", _v4_schema_migrations),
    Step(4, 5, "order lifecycle, payment history, refunds", schema_v5.apply,
         {"payment_modes": len(schema_v5.NEW_MODES)}),
    Step(5, 6, "suppliers, expenses, workers and salaries, drawings", schema_v6.apply),
    Step(6, 7, "inventory items, stock ledger, opening stock, purchase lines", schema_v7.apply),
    Step(7, 8, "shortages, closeouts, offcuts, scrap movements", schema_v8.apply),
    Step(8, 9, "attachments, recurring expenses", schema_v9.apply),
    Step(9, 10, "estimates can be removed", schema_v10.apply),
]


def stored_version(con: sqlite3.Connection) -> int | None:
    try:
        row = con.execute("SELECT value FROM meta WHERE key='schema_version'").fetchone()
        return int(row[0]) if row else None
    except (sqlite3.OperationalError, ValueError):
        return None


def pending(version: int | None, target: int | None = None) -> list[Step]:
    """The steps that take `version` to `target` (default: the program's version); [] when already there."""
    target = db.SCHEMA_VERSION if target is None else target
    out, v = [], version
    while v is not None and v < target:
        step = next((s for s in STEPS if s.from_version == v), None)
        if step is None:
            return []
        out.append(step)
        v = step.to_version
    return out


def allowed_growth(version: int | None) -> dict[str, int]:
    """{table: rows the pending steps may legitimately add} - everything else must keep its exact row count."""
    out: dict[str, int] = {}
    for step in pending(version):
        out["schema_migrations"] = out.get("schema_migrations", 0) + 1   # run_steps records each step it applies
        for table, n in step.adds_rows.items():
            out[table] = out.get(table, 0) + n
    return out


def can_migrate(version: int) -> bool:
    """True when `version` is current or an ordered chain of steps reaches the current version."""
    return version == db.SCHEMA_VERSION or bool(pending(version)) and pending(version)[-1].to_version == db.SCHEMA_VERSION


def run_steps(con: sqlite3.Connection, target: int | None = None, pre_backup: str | None = None) -> list[str]:
    """Apply every pending step, each in its own transaction. Returns 'from->to name' for each applied step.
    Raises MigrationError (that step rolled back; earlier steps stay applied, each is complete in itself)."""
    con.isolation_level = None                         # explicit BEGIN/COMMIT below
    applied = []
    for step in pending(stored_version(con), target):
        try:
            con.execute("BEGIN IMMEDIATE")
            if stored_version(con) != step.from_version:
                raise RuntimeError("the stored version changed while migrating")
            notes = step.apply(con) or []
            con.execute("UPDATE meta SET value=? WHERE key='schema_version'", (str(step.to_version),))
            if _has_table(con, "schema_migrations"):
                con.execute("INSERT OR REPLACE INTO schema_migrations (version, name, applied_at, pre_backup) "
                            "VALUES (?, ?, ?, ?)", (step.to_version, step.name, _now(), pre_backup))
            con.execute("COMMIT")
        except Exception as e:
            try:
                con.execute("ROLLBACK")
            except sqlite3.Error:
                pass
            raise MigrationError(step.name, e) from None
        applied.append(f"{step.from_version}->{step.to_version} {step.name}")
        applied.extend(f"  {n}" for n in notes)
    return applied


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _has_table(con: sqlite3.Connection, name: str) -> bool:
    return con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (name,)).fetchone() is not None


# ---------------------------------------------------------------- what must not change
def table_counts(con: sqlite3.Connection) -> dict[str, int]:
    names = [r[0] for r in con.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name")]
    return {n: con.execute(f'SELECT count(*) FROM "{n}"').fetchone()[0] for n in names}


def legacy_totals(con: sqlite3.Connection) -> dict[str, str]:
    """The legacy report figures, from raw SQL (no application code), as strings so they compare exactly:
    billed, collected, outstanding, credit, margin (sum of job profit), scrap sold, audit-log row count."""
    one = lambda sql: con.execute(sql).fetchone()[0] or 0               # noqa: E731
    billed = one("SELECT sum(amount_paise) FROM jobs WHERE deleted_at IS NULL")
    collected = one("SELECT sum(amount_paise) FROM payments WHERE voided_at IS NULL")
    credit = one("SELECT sum(amount_paise) FROM payments WHERE voided_at IS NULL AND job_id IS NULL")
    linked = one("SELECT sum(p.amount_paise) FROM payments p JOIN jobs j ON j.id = p.job_id "
                 "WHERE p.voided_at IS NULL AND j.deleted_at IS NULL")
    margin = sum((Decimal(r[0]) for r in con.execute("SELECT profit FROM jobs WHERE deleted_at IS NULL")), Decimal(0))
    return {"billed_paise": str(billed), "collected_paise": str(collected), "outstanding_paise": str(billed - linked),
            "credit_paise": str(credit), "margin": str(margin),
            "scrap_sold_paise": str(one("SELECT sum(amount_paise) FROM scrap_sales WHERE voided_at IS NULL")),
            "audit_rows": str(one("SELECT count(*) FROM audit_log"))}

