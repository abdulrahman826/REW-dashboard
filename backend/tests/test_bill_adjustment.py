"""The owner's last step on a finished order: a discount or an extra charge on top of the calculated bill."""
import itertools

from tests.test_authorization import EST

_n = itertools.count(1)


def post(c, path, body=None):
    return c.post(path, json=body or {}, headers={"Idempotency-Key": f"adj-{next(_n)}"})


def finished_order(c, advance=None, weight=9.5):
    c.put("/api/settings", json={"default_sheet_cost_per_kg": 70, "default_scrap_per_kg": 33})
    e = c.post("/api/estimates", json={**EST, "customer_name": "Test Customer Adj"}).json()
    order = post(c, f"/api/estimates/{e['id']}/confirm", {"advance": {"amount_rupees": advance}} if advance else {}).json()["order"]
    post(c, f"/api/jobs/{order['id']}/start")
    return post(c, f"/api/jobs/{order['id']}/complete", {"final_weight_kg": weight}).json()


def test_a_discount_lowers_the_bill_and_the_margin_and_keeps_who_and_why(api_owner):
    done = finished_order(api_owner)
    base = done["amount_rupees"]
    r = post(api_owner, f"/api/jobs/{done['id']}/adjust-bill", {"adjustment_rupees": -100, "note": "regular customer"})
    assert r.status_code == 200
    out = r.json()
    assert out["amount_rupees"] == base - 100 and out["bill_adjustment_rupees"] == -100 and out["bill_note"] == "regular customer"
    assert out["due_paise"] == (base - 100) * 100
    assert out["margin"] == done["margin"] - 100
    events = api_owner.get(f"/api/jobs/{done['id']}/events").json()["items"]
    assert events[-1]["kind"] == "bill_changed" and events[-1]["details"]["bill_adjustment_paise"] == -10000
    audit = api_owner.get("/api/audit", params={"entity": "job"}).json()["items"]
    assert any(a["action"] == "update" and a["after"]["bill_adjustment_paise"] == -10000 for a in audit)


def test_it_replaces_the_earlier_adjustment_zero_removes_it_and_a_reason_is_required(api_owner):
    done = finished_order(api_owner)
    url = f"/api/jobs/{done['id']}/adjust-bill"
    assert post(api_owner, url, {"adjustment_rupees": -50}).status_code == 422
    assert post(api_owner, url, {"adjustment_rupees": -50, "note": "  "}).status_code == 422
    assert post(api_owner, url, {"adjustment_rupees": -50, "note": "first"}).status_code == 200
    again = post(api_owner, url, {"adjustment_rupees": 30, "note": "freight"}).json()
    assert again["amount_rupees"] == done["amount_rupees"] + 30 and again["bill_adjustment_rupees"] == 30
    cleared = post(api_owner, url, {"adjustment_rupees": 0}).json()
    assert cleared["amount_rupees"] == done["amount_rupees"] and cleared["bill_note"] is None


def test_payments_above_a_lowered_bill_become_customer_credit_and_nothing_is_lost(api_owner):
    done = finished_order(api_owner)
    post(api_owner, "/api/payments", {"customer_id": done["customer_id"], "job_id": done["id"], "amount_rupees": done["amount_rupees"]})
    out = post(api_owner, f"/api/jobs/{done['id']}/adjust-bill", {"adjustment_rupees": -200, "note": "discount"}).json()
    assert out["paid_paise"] == (done["amount_rupees"] - 200) * 100 and out["due_paise"] == 0
    credit = api_owner.get("/api/customers", params={"q": "Adj"}).json()["items"][0]
    assert credit["credit_paise"] == 20000


def test_a_discount_cannot_make_the_bill_negative_and_only_completed_cut_orders_qualify(api_owner):
    done = finished_order(api_owner)
    too_big = post(api_owner, f"/api/jobs/{done['id']}/adjust-bill", {"adjustment_rupees": -(done["amount_rupees"] + 1), "note": "x"})
    assert too_big.status_code == 422 and "negative" in too_big.json()["detail"]
    e = api_owner.post("/api/estimates", json={**EST, "customer_name": "Test Customer Adj2"}).json()
    pending = post(api_owner, f"/api/estimates/{e['id']}/confirm").json()["order"]
    refused = post(api_owner, f"/api/jobs/{pending['id']}/adjust-bill", {"adjustment_rupees": -1, "note": "x"})
    assert refused.status_code == 422 and "completed" in refused.json()["detail"]


def test_a_worker_cannot_adjust_a_bill(api_owner, api_asst):
    done = finished_order(api_owner)
    r = post(api_asst, f"/api/jobs/{done['id']}/adjust-bill", {"adjustment_rupees": -10, "note": "x"})
    assert r.status_code == 403
    assert api_owner.get(f"/api/jobs/{done['id']}").json()["amount_rupees"] == done["amount_rupees"]
