"""Acceptance (phase 9): a fully populated database - every kind of record phases 3 to 8 create - is backed up, restored over a
different database through the staged procedure, and answers identically; the whole schema upgrades from the oldest fixture."""
import shutil
import sqlite3

from fastapi.testclient import TestClient

from rinaaz import backup
from rinaaz.api import create_app
from tests.test_finance import END, START, cash, statement, world  # noqa: F401  (the scenario fixture)
from tests.test_migrations import load_v3


def every_table_has_rows(path) -> dict:
    con = sqlite3.connect(path)
    try:
        names = [r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")]
        return {n: con.execute(f'SELECT count(*) FROM "{n}"').fetchone()[0] for n in names}
    finally:
        con.close()


def test_a_populated_database_survives_backup_and_restore_and_gives_the_same_answers(api_owner, api_app, world, tmp_path):  # noqa: F811
    api_owner.post("/api/expenses/1/attachments", json={"filename": "r.pdf", "data_base64": "JVBERi0xLjQKeAolJUVPRgo="},
                   headers={"Idempotency-Key": "acc-1"})
    before = {"statement": statement(api_owner), "cash": cash(api_owner), "balances": api_owner.get("/api/finance/balances").json(),
              "stock": api_owner.get("/api/inventory/items").json(), "dash": api_owner.get("/api/dashboard").json()["finance_month"]}
    live = api_app.state.options["db_path"]
    info = backup.create_backup(live, tmp_path / "bk")
    assert backup.verify_backup(tmp_path / "bk" / info.name).verified

    target_dir = tmp_path / "restored"
    target_dir.mkdir()
    target = target_dir / "rinaaz.db"
    other = create_app(f"sqlite:///{target}", secret_key="test-secret-test-secret")      # a different, empty database to be replaced
    other.state.engine.dispose()                                                         # the application must be stopped first
    backup.staged_replace(tmp_path / "bk" / info.name, target, tmp_path / "bk2")
    counts = every_table_has_rows(target)
    assert counts["stock_movements"] >= 9 and counts["attachments"] == 1 and counts["job_material_closeouts"] >= 2
    assert counts == every_table_has_rows(live)

    restored = TestClient(create_app(f"sqlite:///{target}", secret_key="test-secret-test-secret"))
    assert restored.post("/api/login", json={"username": "owner", "password": "ownerpass1"}).status_code == 200      # users came back too
    assert statement(restored) == before["statement"] and cash(restored) == before["cash"]
    assert restored.get("/api/finance/balances").json() == before["balances"]
    assert restored.get("/api/inventory/items").json() == before["stock"]
    assert cash(restored)["bridge"]["unreconciled_paise"] == 0


def test_the_oldest_fixture_upgrades_to_the_current_schema_with_every_new_table_present(tmp_path):
    from rinaaz import migrations
    from rinaaz.db import SCHEMA_VERSION
    from rinaaz.models import Base
    path = load_v3(tmp_path / "old.db")
    con = sqlite3.connect(path)
    before = migrations.legacy_totals(con)
    migrations.run_steps(con)
    assert migrations.stored_version(con) == SCHEMA_VERSION and migrations.legacy_totals(con) == before
    assert set(Base.metadata.tables) <= set(migrations.table_counts(con))
    assert con.execute("SELECT count(*) FROM expense_categories").fetchone()[0] == 19
    assert con.execute("PRAGMA integrity_check").fetchone()[0] == "ok" and con.execute("PRAGMA foreign_key_check").fetchall() == []
    con.close()
    shutil.rmtree(tmp_path, ignore_errors=True)
