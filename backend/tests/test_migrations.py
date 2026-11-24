"""Migration runner, staged restore/upgrade (spec F.1/F.1a) and dry run, on frozen schema-3 fixtures. tmp_path only."""
import shutil
import sqlite3
from pathlib import Path

import pytest

from rinaaz import backup, migrations
from rinaaz.db import SCHEMA_VERSION, SchemaMismatch, UpgradeRequired, init_db, make_engine
from tests.test_cli_ops import home, run          # noqa: F401  (home is a fixture)

FIXTURES = Path(__file__).parent / "fixtures"
CHAIN = ["3->4 add schema_migrations (no data change)", "4->5 order lifecycle, payment history, refunds",
         "5->6 suppliers, expenses, workers and salaries, drawings",
         "6->7 inventory items, stock ledger, opening stock, purchase lines",
         "7->8 shortages, closeouts, offcuts, scrap movements",
         "8->9 attachments, recurring expenses",
         "9->10 estimates can be removed"]
NEW_V7 = {"material_density_history", "inventory_items", "purchase_lines", "opening_stock_sessions",
          "opening_stock_lines", "stock_counts", "stock_count_lines", "stock_movements"}
NEW_V8 = {"stock_shortages", "stock_shortage_resolutions", "job_material_closeouts", "offcut_records",
          "offcut_valuation_events", "scrap_movements", "leftover_classifications"}
NEW_CUSTOMER = "INSERT INTO customers (name, name_key, created_at) VALUES ('Test Customer W', 'test customer w', '2026-10-21 00:00:00')"


def load_v3(path: Path, name: str = "v3_small.sql") -> Path:
    con = sqlite3.connect(path)
    con.executescript((FIXTURES / name).read_text(encoding="utf-8"))
    con.commit(); con.close()
    return path


def dump(path) -> dict:
    con = sqlite3.connect(f"{Path(path).resolve().as_uri()}?mode=ro", uri=True)
    try:
        names = [r[0] for r in con.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name")]
        return {n: con.execute(f'SELECT * FROM "{n}" ORDER BY 1').fetchall() for n in names}
    finally:
        con.close()


def same_data(now: dict, original: dict) -> bool:
    """Every original row and column is unchanged. Allowed differences: the schema version, columns the steps appended
    (an original row is a prefix of the migrated one), the seeded payment modes, and the tables the steps added."""
    keep = lambda d: [row for row in d["meta"] if row[0] != "schema_version"]                       # noqa: E731
    if keep(now) != keep(original):
        return False
    for table, rows in original.items():
        if table == "meta":
            continue
        got = now[table]
        if len(got) != len(rows) and not (table == "payment_modes" and len(got) > len(rows)):
            return False
        if any(g[:len(r)] != r for g, r in zip(got, rows)):
            return False
    return True


def fresh_db(path: Path) -> None:
    eng = make_engine(f"sqlite:///{path}")
    init_db(eng)
    eng.dispose()                                    # an idle pooled connection would block the exclusive-lock probe


def version(path) -> str:
    con = sqlite3.connect(path)
    try:
        return con.execute("SELECT value FROM meta WHERE key='schema_version'").fetchone()[0]
    finally:
        con.close()


@pytest.fixture()
def live(tmp_path):
    """A schema-3 database with synthetic orders, payments, credit, a scrap sale and a deleted order, plus a v3 backup."""
    data = tmp_path / "data"
    data.mkdir()
    path = load_v3(data / "r.db")
    bdir = tmp_path / "backups"
    info = backup.create_backup(path, bdir)
    return dict(db=path, bdir=bdir, info=info, src=bdir / info.name, original=dump(path), tmp=tmp_path)


# ---------------------------------------------------------------- fixtures and the runner
def test_frozen_fixtures_are_schema_3():
    for name in ("v3_empty.sql", "v3_small.sql"):
        con = sqlite3.connect(":memory:")
        con.executescript((FIXTURES / name).read_text(encoding="utf-8"))
        assert migrations.stored_version(con) == 3
        assert "schema_migrations" not in migrations.table_counts(con)
    con = sqlite3.connect(":memory:")
    con.executescript((FIXTURES / "v3_small.sql").read_text(encoding="utf-8"))
    counts, totals = migrations.table_counts(con), migrations.legacy_totals(con)
    assert counts["jobs"] == 3 and counts["payments"] == 2 and counts["scrap_sales"] == 1
    assert totals["billed_paise"] != "0" and totals["collected_paise"] == "15000" and totals["scrap_sold_paise"] == "9000"


def test_runner_migrates_3_to_4_and_loses_nothing(tmp_path):
    path = load_v3(tmp_path / "a.db")
    con = sqlite3.connect(path)
    before = (migrations.table_counts(con), migrations.legacy_totals(con))
    assert migrations.run_steps(con, pre_backup="rinaaz-x.db") == CHAIN
    after_counts = migrations.table_counts(con)
    new_tables = {"schema_migrations", "job_events", "payment_adjustments", "customer_refunds", "credit_forfeitures"} | \
        NEW_V7 | NEW_V8 | {"attachments", "recurring_expenses"} | \
        {"suppliers", "purchases", "supplier_payments", "supplier_advances", "supplier_advance_allocations", "expense_categories", "expenses", "expense_revisions", "expense_payments", "workers", "salary_history", "salary_periods", "salary_adjustments", "worker_advances", "advance_recoveries", "salary_payments", "owner_drawings"}
    assert {t: n for t, n in after_counts.items() if t not in new_tables | {"payment_modes"}} == \
        {t: n for t, n in before[0].items() if t != "payment_modes"}
    assert after_counts["payment_modes"] == before[0]["payment_modes"] + 5
    assert migrations.legacy_totals(con) == before[1]
    assert con.execute("SELECT version, pre_backup FROM schema_migrations ORDER BY 1").fetchall() == \
        [(v, "rinaaz-x.db") for v in range(4, SCHEMA_VERSION + 1)]
    assert migrations.run_steps(con) == []                                    # rerun is a no-op
    assert con.execute("SELECT count(*) FROM schema_migrations").fetchone()[0] == SCHEMA_VERSION - 3
    con.close()


def test_a_failing_step_rolls_back_completely_and_names_itself(tmp_path, monkeypatch):
    path = load_v3(tmp_path / "a.db")
    original = dump(path)

    def half_done(con):
        con.execute("CREATE TABLE half (x INTEGER)")
        con.execute("DELETE FROM payments")
        raise RuntimeError("boom")

    monkeypatch.setattr(migrations, "STEPS", [migrations.STEPS[0], migrations.Step(3, 4, "half done", half_done),
                                              *migrations.STEPS[2:]])
    con = sqlite3.connect(path)
    with pytest.raises(migrations.MigrationError, match="half done") as e:
        migrations.run_steps(con)
    assert e.value.step == "half done"
    con.close()
    assert dump(path) == original and version(path) == "3"


def test_startup_refuses_an_older_database_and_says_how_to_upgrade(tmp_path):
    path = load_v3(tmp_path / "a.db")
    with pytest.raises(UpgradeRequired, match="migrate") as e:
        init_db(make_engine(f"sqlite:///{path}"))
    assert isinstance(e.value, SchemaMismatch) and (e.value.found, e.value.expected) == ("3", str(SCHEMA_VERSION))
    assert version(path) == "3"                                               # startup never migrates


def test_fresh_database_records_its_initial_schema_row(tmp_path):
    path = tmp_path / "fresh.db"
    init_db(make_engine(f"sqlite:///{path}"))
    con = sqlite3.connect(path)
    assert con.execute("SELECT version, name FROM schema_migrations").fetchall() == [(SCHEMA_VERSION, "initial schema")]
    con.close()


# ---------------------------------------------------------------- dry run
def test_dry_run_reports_and_never_changes_the_live_file(live):
    before = live["db"].read_bytes()
    res = backup.dry_run(live["db"])
    assert res.dry_run and res.source_version == 3 and res.applied == CHAIN
    assert res.counts_after["schema_migrations"] == SCHEMA_VERSION - 3 and res.counts_before["jobs"] == res.counts_after["jobs"] == 3
    assert live["db"].read_bytes() == before and version(live["db"]) == "3"
    assert not list(live["db"].parent.glob(".staging*")) and not list(live["db"].parent.glob("replaced*"))


def test_dry_run_of_a_current_database_applies_nothing(tmp_path):
    path = tmp_path / "now.db"
    init_db(make_engine(f"sqlite:///{path}"))
    assert backup.dry_run(path).applied == []


# ---------------------------------------------------------------- staged upgrade / restore
def test_staged_upgrade_replaces_the_live_file_only_at_the_end(live):
    res = backup.staged_replace(live["src"], live["db"], live["bdir"], pre_backup=live["info"].name)
    assert version(live["db"]) == str(SCHEMA_VERSION) and res.applied and res.source_version == 3
    now = dump(live["db"])
    assert same_data(now, live["original"])
    assert {r[0]: r[3] for r in now["schema_migrations"]} == {v: live["info"].name for v in range(4, SCHEMA_VERSION + 1)}
    assert dump(res.pre) == live["original"] and backup.verify_backup(res.pre).verified
    assert dump(res.kept / "r.db") == live["original"]                         # replaced files are kept, never deleted
    assert not list(live["db"].parent.glob(".staging*"))
    assert not Path(f"{live['db']}-wal").exists() and not Path(f"{live['db']}-shm").exists()
    eng = make_engine(f"sqlite:///{live['db']}")
    init_db(eng)                                                                # the program accepts it
    eng.dispose()


def test_staged_upgrade_of_a_database_that_already_has_a_migration_history(tmp_path):
    """Regression: the history row each step records is allowed growth (an install already at schema 9 failed to upgrade)."""
    path = load_v3(tmp_path / "old.db")
    con = sqlite3.connect(path)
    migrations.run_steps(con, target=9)
    con.close()
    assert version(path) == "9"
    info = backup.create_backup(path, tmp_path / "b")
    res = backup.staged_replace(tmp_path / "b" / info.name, path, tmp_path / "b")
    assert res.source_version == 9 and res.applied == CHAIN[6:] and version(path) == str(SCHEMA_VERSION)


def test_a_current_version_backup_restores_with_no_migration(tmp_path):
    path = tmp_path / "now.db"
    fresh_db(path)
    info = backup.create_backup(path, tmp_path / "b")
    res = backup.staged_replace(tmp_path / "b" / info.name, path, tmp_path / "b")
    assert res.applied == [] and version(path) == str(SCHEMA_VERSION)


def test_a_backup_newer_than_the_program_is_refused(live):
    con = sqlite3.connect(live["src"])
    con.execute("UPDATE meta SET value='99' WHERE key='schema_version'")
    con.commit(); con.close()
    import hashlib, json
    manifest = live["src"].with_suffix(".json")
    data = json.loads(manifest.read_text())
    data.update(schema_version=99, sha256=hashlib.sha256(live["src"].read_bytes()).hexdigest())
    manifest.write_text(json.dumps(data))
    before = live["db"].read_bytes()
    with pytest.raises(backup.RestoreRefused, match="schema"):
        backup.staged_replace(live["src"], live["db"], live["bdir"])
    assert live["db"].read_bytes() == before


def test_a_migration_that_changes_row_counts_blocks_the_swap(live, monkeypatch):
    def lossy(con):
        con.execute("CREATE TABLE schema_migrations (version INTEGER PRIMARY KEY, name TEXT, applied_at TEXT, pre_backup TEXT)")
        con.execute("DELETE FROM payments")

    monkeypatch.setattr(migrations, "STEPS", [migrations.STEPS[0], migrations.Step(3, 4, "lossy", lossy),
                                              *migrations.STEPS[2:]])
    before = live["db"].read_bytes()
    with pytest.raises(backup.BackupError, match="row counts changed"):
        backup.staged_replace(live["src"], live["db"], live["bdir"])
    assert live["db"].read_bytes() == before and not list(live["db"].parent.glob(".staging*"))
    assert [p for p in live["bdir"].iterdir() if p.name.startswith("pre-restore")] == []


def test_changed_totals_block_the_swap(live, monkeypatch):
    def reprice(con):
        con.execute("CREATE TABLE schema_migrations (version INTEGER PRIMARY KEY, name TEXT, applied_at TEXT, pre_backup TEXT)")
        con.execute("UPDATE jobs SET profit = '1' WHERE id = 1")             # same counts, different margin

    monkeypatch.setattr(migrations, "STEPS", [migrations.STEPS[0], migrations.Step(3, 4, "reprice", reprice),
                                              *migrations.STEPS[2:]])
    with pytest.raises(backup.BackupError, match="totals changed"):
        backup.staged_replace(live["src"], live["db"], live["bdir"])
    assert dump(live["db"]) == live["original"]


def test_a_manifest_that_disagrees_with_its_file_blocks_the_swap(tmp_path):
    path = tmp_path / "now.db"
    fresh_db(path)
    info = backup.create_backup(path, tmp_path / "b")
    import json
    manifest = (tmp_path / "b" / info.name).with_suffix(".json")
    data = json.loads(manifest.read_text())
    data["totals"]["billed_paise"] = "999900"
    manifest.write_text(json.dumps(data))
    before = path.read_bytes()
    with pytest.raises(backup.BackupError, match="manifest"):
        backup.staged_replace(tmp_path / "b" / info.name, path, tmp_path / "b")
    assert path.read_bytes() == before


@pytest.mark.parametrize("n", range(1, 9))
def test_failure_injected_at_each_of_the_eight_steps_leaves_the_live_database_whole(live, n):
    """Step 9 (the rollback path) is what these failures exercise; steps 1-5 must not touch the live file at all."""
    before = live["db"].read_bytes()

    def hook(step):
        if step == n:
            raise RuntimeError(f"injected at step {n}")

    with pytest.raises((RuntimeError, backup.BackupError)):
        backup.staged_replace(live["src"], live["db"], live["bdir"], hook=hook)
    assert dump(live["db"]) == live["original"] and version(live["db"]) == "3"
    if n <= 5:
        assert live["db"].read_bytes() == before                                # byte-identical, nothing preserved yet
        assert [p for p in live["bdir"].iterdir() if p.name.startswith("pre-restore")] == []
    assert not list(live["db"].parent.glob(".staging*")) and not list(live["db"].parent.glob("replaced*"))
    assert not Path(f"{live['db']}-wal").exists()
    backup.staged_replace(live["src"], live["db"], live["bdir"])               # and the same upgrade then succeeds
    assert version(live["db"]) == str(SCHEMA_VERSION)


def test_keep_staging_leaves_the_failed_copy_for_diagnosis(live):
    def hook(step):
        if step == 5:
            raise RuntimeError("stop")

    with pytest.raises(RuntimeError):
        backup.staged_replace(live["src"], live["db"], live["bdir"], hook=hook, keep_staging=True)
    kept = list(live["db"].parent.glob(".staging*"))
    assert len(kept) == 1 and (kept[0] / "rinaaz.db").is_file()
    assert dump(live["db"]) == live["original"]


# ---------------------------------------------------------------- WAL
def test_rows_that_exist_only_in_the_wal_survive_preservation_and_replacement(live, tmp_path):
    """A crash image: main file without the newest commits plus its -wal. Everything committed must be preserved."""
    holder = sqlite3.connect(live["db"], isolation_level=None)
    assert holder.execute("PRAGMA journal_mode=WAL").fetchone()[0] == "wal"
    holder.execute("PRAGMA wal_autocheckpoint=0")
    holder.execute(NEW_CUSTOMER)
    crash = tmp_path / "crash"
    crash.mkdir()
    shutil.copy(live["db"], crash / "r.db")
    shutil.copy(f"{live['db']}-wal", crash / "r.db-wal")
    holder.close()
    only_main = sqlite3.connect(f"{(crash / 'r.db').resolve().as_uri()}?mode=ro&immutable=1", uri=True)
    assert only_main.execute("SELECT count(*) FROM customers WHERE name='Test Customer W'").fetchone()[0] == 0
    only_main.close()                                                           # the row is in the WAL only
    res = backup.staged_replace(live["src"], crash / "r.db", live["bdir"])
    for kept in (res.pre, res.kept / "r.db"):
        con = sqlite3.connect(kept)
        assert con.execute("SELECT count(*) FROM customers WHERE name='Test Customer W'").fetchone()[0] == 1
        con.close()
    assert dump(crash / "r.db")["customers"] == live["original"]["customers"]   # replaced by the backup's state
    assert not Path(f"{crash / 'r.db'}-wal").exists()


# ---------------------------------------------------------------- CLI
def test_cli_migrate_dry_run_then_apply(home):                                    # noqa: F811
    db = home / "data" / "r.db"
    db.parent.mkdir()
    load_v3(db)
    before = db.read_bytes()
    dry = run(home, "migrate", "--dry-run")
    assert dry.returncode == 0, dry.stderr
    assert f"dry run: schema 3 -> {SCHEMA_VERSION}" in dry.stdout and "the live database was not changed" in dry.stdout
    assert db.read_bytes() == before
    plan = run(home, "migrate")
    assert plan.returncode == 2 and "--yes" in plan.stdout and db.read_bytes() == before
    done = run(home, "migrate", "--yes")
    assert done.returncode == 0, done.stderr
    assert "pre-migration backup rinaaz-" in done.stdout and "upgraded" in done.stdout and version(db) == str(SCHEMA_VERSION)
    again = run(home, "migrate", "--yes")
    assert again.returncode == 0 and "nothing to do" in again.stdout
    assert run(home, "doctor").returncode == 0


def test_cli_migrate_refuses_an_unknown_version(home):                           # noqa: F811
    db = home / "data" / "r.db"
    db.parent.mkdir()
    load_v3(db)
    con = sqlite3.connect(db)
    con.execute("UPDATE meta SET value='99' WHERE key='schema_version'")
    con.commit(); con.close()
    r = run(home, "migrate", "--yes")
    assert r.returncode == 2 and "cannot upgrade" in r.stderr and version(db) == "99"


def test_cli_restore_of_a_v3_backup_goes_through_the_staged_upgrade(home):         # noqa: F811
    db = home / "data" / "r.db"
    db.parent.mkdir()
    load_v3(db)
    bdir = home / "backups"
    info = backup.create_backup(db, bdir)
    con = sqlite3.connect(db)
    con.execute("UPDATE customers SET name='Changed'")
    con.commit(); con.close()
    r = run(home, "restore", info.name, "--yes")
    assert r.returncode == 0, r.stderr
    assert "upgraded from schema 3" in r.stdout and "previous database saved as" in r.stdout and version(db) == str(SCHEMA_VERSION)
    assert "Changed" not in [row[0] for row in sqlite3.connect(db).execute("SELECT name FROM customers")]


# ---------------------------------------------------------------- a migrated database equals a fresh one
def shape(path) -> tuple:
    """Columns (name, type, not-null, default), triggers and indexes of every table."""
    con = sqlite3.connect(path)
    try:
        tables = {n: sorted((r[1], (r[2] or "").upper().split("(")[0], r[3], None if r[4] is None else r[4].strip("'"))
                            for r in con.execute(f'PRAGMA table_info("{n}")'))
                  for (n,) in con.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")}
        names = lambda kind: sorted(r[0] for r in con.execute(                                   # noqa: E731
            "SELECT name FROM sqlite_master WHERE type=? AND name NOT LIKE 'sqlite_%'", (kind,)))
        return tables, names("trigger"), names("index")
    finally:
        con.close()


def test_a_migrated_database_has_the_same_shape_as_a_fresh_one(tmp_path):
    fresh_db(tmp_path / "fresh.db")
    mig = load_v3(tmp_path / "mig.db")
    con = sqlite3.connect(mig)
    migrations.run_steps(con)
    con.close()
    assert shape(mig) == shape(tmp_path / "fresh.db")
