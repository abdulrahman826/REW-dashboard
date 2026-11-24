"""Idempotency-Key on the money-creating POSTs (lost reply -> safe retry)."""
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select, text

from rinaaz.api import create_app
from rinaaz.cli import create_user
from rinaaz.db import SCHEMA_VERSION, SchemaMismatch, init_db, make_engine
from rinaaz.models import IdempotencyKey, Job, Payment, ScrapSale
from tests.conftest import FakeClock
from tests.test_authorization import JOB, SCRAP

ASSISTANT_JOB = {k: v for k, v in JOB.items() if k not in ("sheet_cost_per_kg", "scrap_per_kg", "density")}


def _count(app, model):
    with app.state.session_factory() as s:
        return s.scalar(select(func.count()).select_from(model))


def _hdr(key):
    return {"Idempotency-Key": key}


def _customer_id(c):
    return c.post("/api/jobs", json=JOB).json()["customer_id"]


def test_replay_returns_same_body_and_status_and_writes_once(api_app, api_owner):
    body = {"customer_id": _customer_id(api_owner), "amount_rupees": 100}
    first = api_owner.post("/api/payments", json=body, headers=_hdr("k-1"))
    again = api_owner.post("/api/payments", json=body, headers=_hdr("k-1"))
    assert first.status_code == again.status_code == 201
    assert again.json() == first.json()
    assert again.headers["idempotency-replayed"] == "true" and "idempotency-replayed" not in first.headers
    assert _count(api_app, Payment) == 1


@pytest.mark.parametrize("path,body", [("/api/jobs", JOB),
                                       ("/api/jobs/extra", {"customer_name": "Test Customer A", "amount_rupees": 300}),
                                       ("/api/scrap-sales", SCRAP)])
def test_other_money_posts_replay_once(api_app, api_owner, path, body):
    a = api_owner.post(path, json=body, headers=_hdr("k-2"))
    b = api_owner.post(path, json=body, headers=_hdr("k-2"))
    assert a.status_code == b.status_code == 201 and a.json() == b.json()
    assert b.headers["idempotency-replayed"] == "true"
    assert _count(api_app, ScrapSale if "scrap" in path else Job) == 1


def test_missing_header_keeps_old_behaviour(api_app, api_owner):
    cid = _customer_id(api_owner)
    for _i in range(2):
        assert api_owner.post("/api/payments", json={"customer_id": cid, "amount_rupees": 10}).status_code == 201
    assert _count(api_app, Payment) == 2 and _count(api_app, IdempotencyKey) == 0


def test_same_key_different_body_or_route_is_422(api_app, api_owner):
    cid = _customer_id(api_owner)
    assert api_owner.post("/api/payments", json={"customer_id": cid, "amount_rupees": 100},
                          headers=_hdr("k-3")).status_code == 201
    r = api_owner.post("/api/payments", json={"customer_id": cid, "amount_rupees": 101}, headers=_hdr("k-3"))
    assert r.status_code == 422 and "key reused with different request" in r.text
    r = api_owner.post("/api/scrap-sales", json=SCRAP, headers=_hdr("k-3"))
    assert r.status_code == 422 and "key reused with different request" in r.text
    assert _count(api_app, Payment) == 1 and _count(api_app, ScrapSale) == 0


def test_another_user_cannot_replay_a_key(api_app, api_owner, api_asst):
    assert api_owner.post("/api/jobs", json=JOB, headers=_hdr("k-4")).status_code == 201
    other = api_asst.post("/api/jobs", json=ASSISTANT_JOB, headers=_hdr("k-4"))
    assert other.status_code == 422 and "different request" in other.text and "idempotency-replayed" not in other.headers
    assert _count(api_app, Job) == 1


def test_keys_expire_after_24_hours_and_are_purged_on_write(tmp_path):
    clock = FakeClock()
    url = f"sqlite:///{tmp_path / 'x.db'}"
    create_user(url, "owner", "owner", "ownerpass1")
    app = create_app(url, secret_key="test-secret-test-secret", clock=clock, session_hours=100)
    c = TestClient(app)
    assert c.post("/api/login", json={"username": "owner", "password": "ownerpass1"}).status_code == 200
    assert c.post("/api/scrap-sales", json=SCRAP, headers=_hdr("old")).status_code == 201
    clock.now += 23 * 3600
    assert c.post("/api/scrap-sales", json=SCRAP, headers=_hdr("old")).headers["idempotency-replayed"] == "true"
    clock.now += 2 * 3600                                  # 25 h after the original
    r = c.post("/api/scrap-sales", json=SCRAP, headers=_hdr("old"))
    assert r.status_code == 201 and "idempotency-replayed" not in r.headers      # expired: executed again
    assert _count(app, ScrapSale) == 2
    assert _count(app, IdempotencyKey) == 1                                      # old row purged, the new one stored


def test_failed_write_stores_no_key(api_app, api_owner):
    r = api_owner.post("/api/payments", json={"customer_id": 999999, "amount_rupees": 100}, headers=_hdr("k-5"))
    assert r.status_code >= 400
    assert _count(api_app, IdempotencyKey) == 0
    cid = _customer_id(api_owner)
    assert api_owner.post("/api/payments", json={"customer_id": cid, "amount_rupees": 5},
                          headers=_hdr("k-5")).status_code == 201


def test_assistant_replay_is_the_masked_response(api_app, api_owner, api_asst):
    api_owner.put("/api/settings", json={"default_sheet_cost_per_kg": 70, "default_scrap_per_kg": 33})
    a = api_asst.post("/api/jobs", json=ASSISTANT_JOB, headers=_hdr("k-6"))
    b = api_asst.post("/api/jobs", json=ASSISTANT_JOB, headers=_hdr("k-6"))
    assert a.status_code == 201 and b.json() == a.json()
    with api_app.state.session_factory() as s:
        stored = s.scalars(select(IdempotencyKey.response_json)).one()
    for forbidden in ("profit", "margin", "sheet_cost", "scrap_per_kg", "rates_source"):
        assert forbidden not in b.text and forbidden not in stored


def test_oversized_key_is_422(api_owner):
    assert api_owner.post("/api/scrap-sales", json=SCRAP, headers=_hdr("x" * 201)).status_code == 422


# ---- schema 2 -> 3 ----
def test_schema_version_is_current_and_idempotency_table_exists(engine):
    assert SCHEMA_VERSION == 10
    with engine.connect() as c:
        cols = {r[1] for r in c.execute(text("PRAGMA table_info(idempotency_keys)"))}
    assert cols == {"key", "user_id", "method_path", "request_hash", "response_status", "response_json", "created_at"}


def test_upgrade_from_2_is_additive_and_never_done_at_startup(tmp_path):
    import sqlite3
    from rinaaz import migrations
    from rinaaz.db import UpgradeRequired
    from tests.test_migrations import load_v3       # the frozen schema-3 database, turned back into schema 2
    path = load_v3(tmp_path / "v2.db", "v3_empty.sql")
    eng = make_engine(f"sqlite:///{path}")
    with eng.begin() as c:
        c.execute(text("DROP TABLE idempotency_keys"))
        c.execute(text("UPDATE meta SET value='2' WHERE key='schema_version'"))
        c.execute(text("INSERT INTO users (username, password_hash, role, active, credential_version, created_at) "
                       "VALUES ('keep','x','owner',1,0,'2026-10-21 00:00:00')"))
    with pytest.raises(UpgradeRequired):            # startup refuses; the ordered steps (run on a staged copy) upgrade
        init_db(eng)
    eng.dispose()
    con = sqlite3.connect(path)
    assert [a.split()[0] for a in migrations.run_steps(con)] == ["2->3", "3->4", "4->5", "5->6", "6->7", "7->8", "8->9", "9->10"]
    assert con.execute("SELECT value FROM meta WHERE key='schema_version'").fetchone()[0] == str(SCHEMA_VERSION)
    assert con.execute("SELECT count(*) FROM idempotency_keys").fetchone()[0] == 0
    assert "keep" in [r[0] for r in con.execute("SELECT username FROM users")]
    assert migrations.run_steps(con) == []          # nothing left to do
    con.close()
    init_db(make_engine(f"sqlite:///{path}"))       # now starts


@pytest.mark.parametrize("stored", ["1", "99", "x"])
def test_other_versions_still_refuse(tmp_path, stored):
    eng = make_engine(f"sqlite:///{tmp_path / 'o.db'}")
    init_db(eng)
    with eng.begin() as c:
        c.execute(text("UPDATE meta SET value=:v WHERE key='schema_version'"), {"v": stored})
    with pytest.raises(SchemaMismatch):
        init_db(eng)
