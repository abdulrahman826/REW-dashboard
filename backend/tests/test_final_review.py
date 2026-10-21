"""Regression tests for the final whole-branch review findings."""
import importlib
import sys
from datetime import date

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from rinaaz import cli, reports, services as svc
from rinaaz.models import AuditLog, User
from tests.test_authorization import EST, JOB, ORDER
from tests.test_services import T1


# ---- A: the commit happens before the response is sent ----
def test_failed_commit_is_a_500_and_nothing_persists(api_app, monkeypatch):
    c = TestClient(api_app, raise_server_exceptions=False)
    assert c.post("/api/login", json={"username": "owner", "password": "ownerpass1"}).status_code == 200
    with monkeypatch.context() as m:
        m.setattr(Session, "commit", lambda self: (_ for _ in ()).throw(RuntimeError("disk full")))
        assert c.post("/api/jobs", json=JOB).status_code == 500
    assert c.get("/api/jobs").json() == {"items": [], "total": 0}
    assert c.post("/api/jobs", json=JOB).status_code == 201
    assert len(c.get("/api/jobs").json()["items"]) == 1


# ---- B: customer edits are audited ----
def _audits(session):
    return session.scalars(select(AuditLog).where(AuditLog.entity == "customer", AuditLog.action == "update")).all()


def test_save_customer_audits_phone_place_changes(session, user):
    svc.save_customer(session, user, name="Test Customer A")
    svc.save_customer(session, user, name="Test Customer A", phone="111")
    svc.save_customer(session, user, name="test customer a", phone="222", place="Town")
    first, second = _audits(session)
    assert first.before == {"phone": None, "place": None} and first.after == {"phone": "111", "place": None}
    assert second.before == {"phone": "111", "place": None} and second.after == {"phone": "222", "place": "Town"}


def test_save_customer_unchanged_values_write_no_audit(session, user):
    svc.save_customer(session, user, name="Test Customer A")
    svc.save_customer(session, user, name="Test Customer A", phone="111", place="Town")
    svc.save_customer(session, user, name="Test Customer A", phone="111", place="Town")
    svc.save_customer(session, user, name="Test Customer A")
    assert len(_audits(session)) == 1


def test_assistant_and_owner_can_save_customer(session, user):
    asst = User(username="asst", password_hash="x", role="assistant")
    session.add(asst)
    session.flush()
    assert svc.save_customer(session, asst, name="Test Customer A", phone="1").phone == "1"
    assert svc.save_customer(session, user, name="Test Customer A", phone="2").phone == "2"
    assert len(_audits(session)) == 2


def test_customer_endpoint_audits_update(api_owner, api_asst):
    assert api_asst.post("/api/customers", json={"name": "Test Customer A", "phone": "1"}).status_code == 200
    assert api_owner.post("/api/customers", json={"name": "Test Customer A", "place": "Town"}).status_code == 200
    assert api_owner.get("/api/customers").json()["items"][0]["phone"] == "1"


# ---- C: summary paid/due honours partial payments ----
def test_summary_counts_partial_payments(session, user):
    svc.create_job(session, user, **T1)
    b = svc.create_job(session, user, **T1)
    svc.add_payment(session, user, customer_id=b.customer_id, job_id=b.id, paid_on=date(2026, 10, 21),
                    amount_rupees=1000)
    s = reports.summary(session, date(2026, 10, 1), date(2026, 11, 1))
    assert (s["income_paise"], s["paid_paise"], s["due_paise"]) == (290000, 100000, 190000)


# ---- D: assistants cannot set density ----
DENSITY_ROUTES = [("/api/jobs", JOB, 201), ("/api/calc/order", ORDER, 200),
                  ("/api/calc/estimate", EST, 200), ("/api/estimates", EST, 201)]


@pytest.mark.parametrize("path,body,ok", DENSITY_ROUTES)
def test_assistant_density_is_403_without_it_is_fine(api_asst, api_owner, path, body, ok):
    api_owner.put("/api/settings", json={"default_sheet_cost_per_kg": 70, "default_scrap_per_kg": 33})
    # On orders assistants send neither density nor rates (D-6: the owner's defaults apply); estimates keep rates.
    drop = {"density"} | ({"sheet_cost_per_kg", "scrap_per_kg"} if path in ("/api/jobs", "/api/calc/order") else set())
    assert api_asst.post(path, json=body).status_code == 403
    without = {k: v for k, v in body.items() if k not in drop}
    assert api_asst.post(path, json=without).status_code == ok
    assert api_asst.post(path, json={**without, "density": None}).status_code == ok
    assert api_owner.post(path, json=body).status_code == ok


# ---- E: absurd input is a 422, never a 500 ----
ORDER_BAD = [{"price_per_kg": 1e30}, {"pieces": 10**20}, {"width_in": 0}, {"width_in": 10001}, {"height_in": -1},
             {"thickness_mm": 1001}, {"weight_kg": 0}, {"weight_kg": 1e9}, {"sheet_cost_per_kg": -1},
             {"scrap_per_kg": 1e9}, {"density": 101}, {"density": 0}]


@pytest.mark.parametrize("bad", ORDER_BAD)
def test_absurd_order_input_is_422(api_owner, bad):
    assert api_owner.post("/api/calc/order", json={**ORDER, **bad}).status_code == 422
    assert api_owner.post("/api/jobs", json={**JOB, **bad}).status_code == 422


@pytest.mark.parametrize("bad", [{"sell_per_kg": 1e30}, {"sell_per_kg": 0}, {"loss_share": 1}, {"loss_share": -0.1},
                                 {"side_a_in": 10001}, {"pieces": 10**20}, {"scrap_per_kg": 1e9}])
def test_absurd_estimate_input_is_422(api_owner, bad):
    assert api_owner.post("/api/calc/estimate", json={**EST, **bad}).status_code == 422
    assert api_owner.post("/api/estimates", json={**EST, **bad}).status_code == 422


def test_absurd_money_and_query_values_are_422(api_owner):
    cid = api_owner.post("/api/jobs", json=JOB).json()["customer_id"]
    extra = {"customer_name": "Test Customer A", "amount_rupees": 10**18}
    assert api_owner.post("/api/jobs/extra", json=extra).status_code == 422
    assert api_owner.post("/api/payments", json={"customer_id": cid, "amount_rupees": 10**18}).status_code == 422
    assert api_owner.get("/api/reports/monthly", params={"year": 9999}).status_code == 422
    assert api_owner.get("/api/jobs", params={"limit": -1}).status_code == 422
    assert api_owner.get("/api/reports/weekly", params={"start": "2026-10-01", "weeks": 100000}).status_code == 422


def test_normal_values_still_work(api_owner):
    assert api_owner.post("/api/jobs/extra", json={"customer_name": "Test Customer A", "amount_rupees": 500}).status_code == 201
    assert api_owner.get("/api/reports/monthly", params={"year": 2026}).status_code == 200
    assert api_owner.get("/api/jobs", params={"limit": 5}).status_code == 200


# ---- F: RINAAZ_DB is required ----
def test_cli_requires_db(monkeypatch, capsys):
    monkeypatch.delenv("RINAAZ_DB", raising=False)
    monkeypatch.setattr(sys, "argv", ["cli", "create-user", "bob", "owner"])
    with pytest.raises(SystemExit) as e:
        cli.main()
    assert "RINAAZ_DB" in str(e.value)


def test_main_requires_db(monkeypatch):
    monkeypatch.delenv("RINAAZ_DB", raising=False)
    monkeypatch.setenv("RINAAZ_SECRET", "x" * 32)
    monkeypatch.delitem(sys.modules, "rinaaz.main", raising=False)
    with pytest.raises(RuntimeError, match="RINAAZ_DB"):
        importlib.import_module("rinaaz.main")
