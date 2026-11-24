"""Removing what was entered by mistake: estimates, customers, empty salary months, and undoing an expense void."""
import itertools
import sqlite3

import pytest

from tests.test_authorization import EST

_n = itertools.count(1)


def post(c, path, body=None):
    return c.post(path, json=body or {}, headers={"Idempotency-Key": f"rm-{next(_n)}"})


def estimate(c, customer="Test Customer A", worker=False):
    body = {k: v for k, v in EST.items() if not (worker and k in ("density", "sheet_cost_per_kg", "scrap_per_kg"))}
    return c.post("/api/estimates", json={**body, "customer_name": customer}).json()


# ---------------------------------------------------------------- estimates
def test_an_estimate_made_by_mistake_is_removed_by_the_owner_or_a_worker_with_a_reason(api_owner, api_asst):
    api_owner.put("/api/settings", json={"default_sheet_cost_per_kg": 70, "default_scrap_per_kg": 33})
    mine, theirs = estimate(api_owner), estimate(api_asst, worker=True)
    assert api_asst.post(f"/api/estimates/{theirs['id']}/delete", json={"reason": " "}).status_code == 422
    assert api_asst.post(f"/api/estimates/{theirs['id']}/delete", json={"reason": "wrong size"}).json() == {"id": theirs["id"], "deleted": True}
    assert api_owner.post(f"/api/estimates/{mine['id']}/delete", json={"reason": "duplicate"}).status_code == 200
    assert api_owner.get("/api/estimates").json()["total"] == 0
    for path in (f"/api/estimates/{mine['id']}", f"/api/estimates/{mine['id']}/order-draft"):
        assert api_owner.get(path).status_code == 404
    assert api_owner.post(f"/api/estimates/{mine['id']}/delete", json={"reason": "again"}).status_code == 404
    assert post(api_owner, f"/api/estimates/{mine['id']}/confirm").status_code == 404
    audit = api_owner.get("/api/audit", params={"entity": "estimate"}).json()["items"]
    assert any(a["action"] == "delete" and a["after"]["reason"] == "duplicate" for a in audit)       # the history keeps who and why


def test_an_estimate_with_a_live_order_cannot_be_removed_until_the_order_is_gone(api_owner):
    e = estimate(api_owner)
    order = post(api_owner, f"/api/estimates/{e['id']}/confirm").json()["order"]
    refused = api_owner.post(f"/api/estimates/{e['id']}/delete", json={"reason": "oops"})
    assert refused.status_code == 409 and f"order #{order['order_no']}" in refused.json()["detail"]
    api_owner.post(f"/api/jobs/{order['id']}/cancel", json={"reason": "customer withdrew"})
    assert api_owner.post(f"/api/estimates/{e['id']}/delete", json={"reason": "oops"}).status_code == 200


# ---------------------------------------------------------------- customers
def test_an_unused_customer_is_removed_and_one_with_history_never_is(api_owner, api_asst):
    spare = api_owner.post("/api/customers", json={"name": "Test Customer Mistake"}).json()
    assert api_asst.post(f"/api/customers/{spare['id']}/delete", json={"reason": "x"}).status_code == 403
    assert api_owner.post(f"/api/customers/{spare['id']}/delete", json={"reason": " "}).status_code == 422
    assert api_owner.post(f"/api/customers/{spare['id']}/delete", json={"reason": "typed twice"}).status_code == 200
    assert api_owner.get(f"/api/customers/{spare['id']}").status_code == 404
    assert api_owner.post("/api/customers", json={"name": "Test Customer Mistake"}).status_code == 200          # the name is free again
    used = estimate(api_owner, "Test Customer Used")
    cid = api_owner.get("/api/customers", params={"q": "Used"}).json()["items"][0]["id"]
    r = api_owner.post(f"/api/customers/{cid}/delete", json={"reason": "no"})
    assert r.status_code == 409 and "1 estimates" in r.json()["detail"] and "merge" in r.json()["detail"]
    api_owner.post(f"/api/estimates/{used['id']}/delete", json={"reason": "gone"})
    assert api_owner.post(f"/api/customers/{cid}/delete", json={"reason": "no"}).status_code == 409           # the removed estimate is still history


# ---------------------------------------------------------------- salary months
def test_a_salary_month_generated_by_mistake_is_removed_only_while_empty(api_owner, api_asst):
    w = api_owner.post("/api/workers", json={"name": "Test Worker A", "joined_on": "2026-01-01", "monthly_salary_rupees": 20000}).json()
    made = api_owner.post("/api/salary-periods/generate", json={"period": "2026-11"}).json()["created"][0]
    other = api_owner.post("/api/salary-periods/generate", json={"period": "2026-12"}).json()["created"][0]
    assert api_asst.post(f"/api/salary-periods/{made['id']}/delete", json={"reason": "x"}).status_code == 403
    assert api_owner.post(f"/api/salary-periods/{made['id']}/delete", json={"reason": " "}).status_code == 422
    assert api_owner.post(f"/api/salary-periods/{made['id']}/delete", json={"reason": "wrong month"}).status_code == 200
    assert api_owner.get("/api/salary-periods", params={"period": "2026-11"}).json()["total"] == 0
    again = api_owner.post("/api/salary-periods/generate", json={"period": "2026-11"}).json()                    # it can be generated afresh
    assert len(again["created"]) == 1
    bonus = api_owner.post(f"/api/salary-periods/{other['id']}/adjustments", json={"kind": "bonus", "amount_rupees": 10, "reason": "x"}).json()
    refused = api_owner.post(f"/api/salary-periods/{other['id']}/delete", json={"reason": "no"})
    assert refused.status_code == 422 and "void them first" in refused.json()["detail"]
    api_owner.post(f"/api/salary-adjustments/{bonus['id']}/void", json={"reason": "undo"})
    assert api_owner.post(f"/api/salary-periods/{other['id']}/delete", json={"reason": "no"}).status_code == 422       # voided is still history
    api_owner.post(f"/api/salary-periods/{again['created'][0]['id']}/close")
    assert w["id"]


# ---------------------------------------------------------------- undoing a mistaken void
def test_an_expense_voided_by_mistake_can_be_restored_by_the_owner(api_owner, api_asst):
    cats = {c["name"]: c["id"] for c in api_owner.get("/api/expense-categories").json()["items"]}
    e = post(api_asst, "/api/expenses", {"category_id": cats["Water"], "description": "Test water", "amount_rupees": 400}).json()
    api_owner.post(f"/api/expenses/{e['id']}/void", json={"reason": "thought it was a duplicate"})
    assert api_owner.get("/api/expenses").json()["total"] == 0
    assert api_asst.post(f"/api/expenses/{e['id']}/restore").status_code == 403
    r = api_owner.post(f"/api/expenses/{e['id']}/restore")
    assert r.status_code == 200 and r.json()["voided"] is False
    assert api_owner.get("/api/expenses").json()["totals"]["amount_paise"] == 40000
    assert api_owner.post(f"/api/expenses/{e['id']}/restore").status_code == 422                                  # not voided any more
    assert api_owner.patch(f"/api/expenses/{e['id']}", json={"description": "Test water bill"}).status_code == 200  # editable again
    assert any(a["action"] == "restore" for a in api_owner.get("/api/audit", params={"entity": "expense"}).json()["items"])
