"""Regression tests: deleting orders never makes recorded cash disappear or become an orphan (DECISIONS D-2, D-4, D-5).

Reported scenario: every order was deleted, yet the dashboard still showed "Collected this month". That is the designed
result: a payment is money that was actually received. Deleting its order detaches the payment into customer credit
(audited); only an owner VOID removes cash from the totals, and the void keeps the audit trail.
These tests pin that behaviour so that it can neither silently change nor produce orphaned payments."""
from datetime import date

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

RATES = dict(sheet_cost_per_kg=70, scrap_per_kg=33, density=7.9)
SIZE = dict(width_in=12, height_in=48, thickness_mm=2, pieces=2)


def new_order(c, price, kg=10, name="Test Customer A", **extra):
    r = c.post("/api/jobs", json={"customer_name": name, **SIZE, "weight_kg": kg, "price_per_kg": price, **RATES, **extra})
    assert r.status_code == 201, r.text
    return r.json()


def phone_pay_id(c):
    return next(m["id"] for m in c.get("/api/reference").json()["payment_modes"] if m["name"] == "Phone Pay")


def delete(c, job_id, reason="test order"):
    r = c.post(f"/api/jobs/{job_id}/delete", json={"reason": reason})
    assert r.status_code == 200, r.text


def live_payments_on_deleted_orders(app) -> int:
    with app.state.session_factory() as s:
        return s.execute(text("select count(*) from payments p join jobs j on j.id = p.job_id "
                              "where p.voided_at is null and j.deleted_at is not null")).scalar()


# ---------- the reported scenario ----------
def test_all_orders_deleted_dashboard_keeps_collected_as_customer_credit(api_owner, api_asst):
    job = new_order(api_owner, price=270, kg=10, paid=True, payment_mode_id=phone_pay_id(api_owner))   # Rs 2,700, paid in full
    assert job["amount_rupees"] == 2700
    before = api_owner.get("/api/dashboard").json()
    assert before["month"]["billed_paise"] == 270000 and before["month"]["collected_paise"] == 270000
    assert before["credit_total_paise"] == 0

    delete(api_owner, job["id"])

    d = api_owner.get("/api/dashboard").json()
    m = d["month"]
    assert (m["orders"], m["billed_paise"]) == (0, 0)
    assert (m["margin"], m["profit"]) == (0, 0)                      # no orders -> no margin, no profit
    assert m["collected_paise"] == 270000                            # the cash was received and is still on record
    assert d["credit_total_paise"] == 270000                         # ...and the dashboard shows where it went: customer credit
    assert m["collected_paise"] == d["credit_total_paise"]           # the two figures reconcile exactly
    assert d["outstanding_total_paise"] == 0 and d["top_dues"] == [] and d["recent_orders"] == []
    assert d["today"]["collected_paise"] == 270000 and d["today"]["billed_paise"] == 0

    pays = api_owner.get("/api/payments", params={"customer_id": job["customer_id"]}).json()["items"]
    assert len(pays) == 1
    p = pays[0]
    assert (p["job_id"], p["amount_paise"], p["voided"], p["mode"]) == (None, 270000, False, "Phone Pay")
    assert "order #1 deleted" in p["note"]                           # the screen can explain why it is credit

    cust = api_owner.get(f"/api/customers/{job['customer_id']}").json()
    assert (cust["invoiced_paise"], cust["collected_paise"], cust["outstanding_paise"], cust["credit_paise"]) == (0, 270000, 0, 270000)

    a = api_asst.get("/api/dashboard").json()                        # the assistant sees the same collected figure, no owner data
    assert a["today"]["collected_paise"] == 270000 and a["outstanding_total_paise"] == 0


def test_voiding_the_detached_payment_is_the_correction_and_keeps_the_audit_trail(api_owner, api_asst):
    job = new_order(api_owner, price=270, paid=True, payment_mode_id=phone_pay_id(api_owner))
    delete(api_owner, job["id"])
    pay = api_owner.get("/api/payments", params={"customer_id": job["customer_id"]}).json()["items"][0]

    assert api_asst.post(f"/api/payments/{pay['id']}/void", json={"reason": "entered by mistake"}).status_code == 403
    assert api_owner.get("/api/dashboard").json()["month"]["collected_paise"] == 270000          # unchanged by a refused void

    assert api_owner.post(f"/api/payments/{pay['id']}/void", json={"reason": "test payment, no money received"}).status_code == 200
    d = api_owner.get("/api/dashboard").json()
    assert d["month"]["collected_paise"] == 0 and d["credit_total_paise"] == 0

    history = api_owner.get("/api/payments", params={"customer_id": job["customer_id"], "include_voided": True}).json()["items"]
    assert [(h["id"], h["voided"], h["void_reason"]) for h in history] == [(pay["id"], True, "test payment, no money received")]
    actions = [(a["action"]) for a in reversed(api_owner.get("/api/audit", params={"entity": "payment", "entity_id": pay["id"]}).json()["items"])]
    assert actions == ["create", "detach", "void"]                    # nothing was erased: create -> detach on delete -> void


# ---------- orphans are impossible ----------
def test_no_live_payment_points_at_a_deleted_order_whatever_the_payment_history(api_owner, api_app):
    a, b, c3 = (new_order(api_owner, price=145, name="Test Customer A") for _ in range(3))             # three Rs 1,450 orders
    cid = a["customer_id"]
    api_owner.post("/api/payments", json={"customer_id": cid, "job_id": a["id"], "amount_rupees": 400})           # partial
    api_owner.post("/api/payments", json={"customer_id": cid, "job_id": b["id"], "amount_rupees": 1450})          # full
    api_owner.post("/api/payments", json={"customer_id": cid, "job_id": c3["id"], "amount_rupees": 2000})         # overpayment -> credit 550
    collected_before = api_owner.get("/api/reports/summary", params={"start": date.today().isoformat(), "end": "2999-01-01"}).json()["collected_paise"]
    assert collected_before == 385000

    for j in (a, b, c3):
        delete(api_owner, j["id"])

    assert live_payments_on_deleted_orders(api_app) == 0
    with api_app.state.session_factory() as s:
        assert s.execute(text("pragma foreign_key_check")).fetchall() == []
    s = api_owner.get("/api/reports/summary", params={"start": date.today().isoformat(), "end": "2999-01-01"}).json()
    assert s["collected_paise"] == 385000 and s["credit_now_paise"] == 385000 and s["outstanding_now_paise"] == 0
    assert {p["job_id"] for p in api_owner.get("/api/payments", params={"customer_id": cid}).json()["items"]} == {None}
    detach_rows = api_owner.get("/api/audit", params={"entity": "payment", "action": "detach"}).json()
    assert detach_rows["total"] == 3                                  # one audited detach per payment that was linked to a deleted order


def test_credit_from_deleted_orders_can_be_applied_to_a_new_order_without_changing_collected(api_owner):
    job = new_order(api_owner, price=270, paid=True)                  # Rs 2,700 paid
    delete(api_owner, job["id"])
    nxt = new_order(api_owner, price=100, kg=10)                      # Rs 1,000 new order, unpaid
    r = api_owner.post(f"/api/customers/{job['customer_id']}/apply-credit")
    assert r.status_code == 200 and r.json()["applied_paise"] == 100000
    cust = api_owner.get(f"/api/customers/{job['customer_id']}").json()
    assert (cust["collected_paise"], cust["outstanding_paise"], cust["credit_paise"]) == (270000, 0, 170000)
    assert api_owner.get(f"/api/jobs/{nxt['id']}").json()["status"] == "PAID"


def test_database_refuses_to_hard_delete_an_order_that_has_payments(api_owner, api_app):
    job = new_order(api_owner, price=145, paid=True)
    with api_app.state.session_factory() as s:
        with pytest.raises(IntegrityError):                           # foreign key payments.job_id -> jobs.id is enforced
            s.execute(text("delete from jobs where id = :i"), {"i": job["id"]})
            s.commit()


def test_the_api_has_no_way_to_hard_delete_orders_payments_or_customers(api_app):
    methods = {(m.upper(), path) for path, item in api_app.openapi()["paths"].items() for m in item}
    destructive = {(m, p) for m, p in methods if m == "DELETE" and any(x in p for x in ("/jobs", "/payments", "/customers", "/scrap-sales"))}
    assert destructive == set()
