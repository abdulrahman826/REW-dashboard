"""Suppliers, bills, payments, advances and allocations (spec C.6, D.5). All through the API on a temp database."""
import itertools
import sqlite3

import pytest

_n = itertools.count(1)


def post(c, path, body=None):
    return c.post(path, json=body or {}, headers={"Idempotency-Key": f"sup-{next(_n)}"})


@pytest.fixture()
def sup(api_owner):
    r = api_owner.post("/api/suppliers", json={"name": "Test Supplier A", "phone": "000"})
    assert r.status_code == 201, r.text
    return r.json()


def bill(c, supplier_id, invoice="INV-1", total=10000, **extra):
    r = post(c, "/api/purchases", {"supplier_id": supplier_id, "invoice_no": invoice, "purchase_date": "2026-11-01",
                                   "bill_total_rupees": total, **extra})
    assert r.status_code == 201, r.text
    return r.json()


def account(c, supplier_id):
    return c.get(f"/api/suppliers/{supplier_id}").json()


def count(app, table):
    con = sqlite3.connect(str(app.state.engine.url.database))
    try:
        return con.execute(f"SELECT count(*) FROM {table}").fetchone()[0]
    finally:
        con.close()


# ---------------------------------------------------------------- suppliers
def test_supplier_names_are_unique_ignoring_case_and_spacing(api_owner, sup):
    r = api_owner.post("/api/suppliers", json={"name": "  test   SUPPLIER a "})
    assert r.status_code == 409
    assert api_owner.post("/api/suppliers", json={"name": "Test Supplier B"}).status_code == 201
    assert api_owner.post("/api/suppliers", json={"name": "   "}).status_code == 422


def test_supplier_can_be_edited_and_deactivated_never_deleted(api_owner, sup):
    r = api_owner.patch(f"/api/suppliers/{sup['id']}", json={"place": "Hyderabad", "active": False})
    assert r.status_code == 200 and r.json()["active"] is False and r.json()["place"] == "Hyderabad"
    assert api_owner.get("/api/suppliers").json()["total"] == 0
    assert api_owner.get("/api/suppliers", params={"include_inactive": True}).json()["total"] == 1
    assert post(api_owner, "/api/purchases", {"supplier_id": sup["id"], "invoice_no": "X", "purchase_date": "2026-11-01",
                                              "bill_total_rupees": 5}).status_code == 422       # inactive supplier


# ---------------------------------------------------------------- bills
def test_a_bill_has_a_unique_invoice_per_supplier_until_it_is_voided(api_owner, sup):
    first = bill(api_owner, sup["id"])
    assert first["status"] == "unpaid" and first["outstanding_paise"] == 1_000_000
    dup = post(api_owner, "/api/purchases", {"supplier_id": sup["id"], "invoice_no": "inv-1", "purchase_date": "2026-11-02",
                                             "bill_total_rupees": 10})
    assert dup.status_code == 409
    assert api_owner.post(f"/api/purchases/{first['id']}/void", json={"reason": "entered twice"}).json()["voided"] is True
    again = bill(api_owner, sup["id"])                              # the number is free again
    assert again["id"] != first["id"]
    other = api_owner.post("/api/suppliers", json={"name": "Test Supplier B"}).json()
    bill(api_owner, other["id"], invoice="INV-1")                   # the same number at another supplier is fine


def test_bill_amounts_take_paise_but_no_more(api_owner, sup):
    assert bill(api_owner, sup["id"], total="1234.56")["bill_total_paise"] == 123456
    bad = post(api_owner, "/api/purchases", {"supplier_id": sup["id"], "invoice_no": "I2", "purchase_date": "2026-11-01",
                                             "bill_total_rupees": "10.005"})
    assert bad.status_code == 422
    for body in ({"bill_total_rupees": 0}, {"bill_total_rupees": -5}, {"bill_total_rupees": 100, "additional_charges_rupees": 200},
                 {"bill_total_rupees": 100, "due_date": "2026-10-01"}):
        r = post(api_owner, "/api/purchases", {"supplier_id": sup["id"], "invoice_no": "I3", "purchase_date": "2026-11-01", **body})
        assert r.status_code == 422, body


def test_a_bill_is_a_payable_not_an_expense(api_owner, api_app, sup):
    bill(api_owner, sup["id"])
    assert count(api_app, "expenses") == 0
    assert account(api_owner, sup["id"])["outstanding_paise"] == 1_000_000


# ---------------------------------------------------------------- payments
def test_part_payments_move_the_status_and_never_exceed_the_bill(api_owner, api_app, sup):
    b = bill(api_owner, sup["id"])
    pay = post(api_owner, f"/api/purchases/{b['id']}/payments", {"amount_rupees": 4000, "reference": "UTR1", "paid_on": "2026-11-05"})
    assert pay.status_code == 201 and pay.json()["amount_paise"] == 400_000
    acc = account(api_owner, sup["id"])
    assert acc["bills"][0]["status"] == "part" and acc["outstanding_paise"] == 600_000
    over = post(api_owner, f"/api/purchases/{b['id']}/payments", {"amount_rupees": 6000.01})
    assert over.status_code == 422 and "advance" in over.json()["detail"]
    assert post(api_owner, f"/api/purchases/{b['id']}/payments", {"amount_rupees": 6000}).status_code == 201
    acc = account(api_owner, sup["id"])
    assert acc["bills"][0]["status"] == "paid" and acc["outstanding_paise"] == 0
    assert count(api_app, "expenses") == 0                                    # paying a supplier is never an expense


def test_voiding_a_payment_restores_the_balance_and_needs_a_reason(api_owner, sup):
    b = bill(api_owner, sup["id"])
    p = post(api_owner, f"/api/purchases/{b['id']}/payments", {"amount_rupees": 1000}).json()
    assert api_owner.post(f"/api/supplier-payments/{p['id']}/void", json={"reason": ""}).status_code == 422
    assert api_owner.post(f"/api/supplier-payments/{p['id']}/void", json={"reason": "wrong bill"}).status_code == 200
    assert account(api_owner, sup["id"])["outstanding_paise"] == 1_000_000
    assert api_owner.post(f"/api/supplier-payments/{p['id']}/void", json={"reason": "again"}).status_code == 422


def test_an_unpaid_bill_past_its_due_date_is_overdue(api_owner, sup):
    bill(api_owner, sup["id"], invoice="OLD", total=500, due_date="2026-11-02")
    acc = account(api_owner, sup["id"])
    assert acc["bills"][0]["status"] == "overdue" and acc["overdue_paise"] == 50_000 and acc["bills_open"] == 1


def test_a_bill_with_payments_or_allocations_cannot_be_voided(api_owner, sup):
    b = bill(api_owner, sup["id"])
    p = post(api_owner, f"/api/purchases/{b['id']}/payments", {"amount_rupees": 100}).json()
    assert api_owner.post(f"/api/purchases/{b['id']}/void", json={"reason": "x"}).status_code == 422
    api_owner.post(f"/api/supplier-payments/{p['id']}/void", json={"reason": "undo"})
    assert api_owner.post(f"/api/purchases/{b['id']}/void", json={"reason": "x"}).status_code == 200
    assert post(api_owner, f"/api/purchases/{b['id']}/payments", {"amount_rupees": 1}).status_code == 422   # voided bill


# ---------------------------------------------------------------- advances and allocation
def test_an_advance_is_an_asset_not_an_expense_and_adds_no_stock(api_owner, api_app, sup):
    adv = post(api_owner, f"/api/suppliers/{sup['id']}/advances", {"amount_rupees": 5000, "reference": "ADV1"})
    assert adv.status_code == 201
    acc = account(api_owner, sup["id"])
    assert acc["advance_remaining_paise"] == 500_000 and acc["outstanding_paise"] == 0 and acc["net_paise"] == -500_000
    assert count(api_app, "expenses") == 0 and count(api_app, "purchases") == 0


def test_allocating_an_advance_reduces_the_bill_without_any_cash(api_owner, api_app, sup):
    b = bill(api_owner, sup["id"])
    adv = post(api_owner, f"/api/suppliers/{sup['id']}/advances", {"amount_rupees": 3000}).json()
    pays_before = count(api_app, "supplier_payments")
    r = api_owner.post(f"/api/supplier-advances/{adv['id']}/allocations", json={"purchase_id": b["id"], "amount_rupees": 2500})
    assert r.status_code == 201
    acc = account(api_owner, sup["id"])
    assert acc["outstanding_paise"] == 750_000 and acc["advance_remaining_paise"] == 50_000
    assert acc["bills"][0]["allocated_paise"] == 250_000 and acc["bills"][0]["paid_paise"] == 0
    assert acc["advances"][0]["remaining_paise"] == 50_000
    assert count(api_app, "supplier_payments") == pays_before                  # no cash moved


def test_allocation_limits(api_owner, sup):
    b = bill(api_owner, sup["id"], total=1000)
    adv = post(api_owner, f"/api/suppliers/{sup['id']}/advances", {"amount_rupees": 3000}).json()
    url = f"/api/supplier-advances/{adv['id']}/allocations"
    assert api_owner.post(url, json={"purchase_id": b["id"], "amount_rupees": 1000.01}).status_code == 422      # more than owed
    assert api_owner.post(url, json={"purchase_id": b["id"], "amount_rupees": 600}).status_code == 201
    assert api_owner.post(url, json={"purchase_id": b["id"], "amount_rupees": 500}).status_code == 422        # only 400 owed now
    big = bill(api_owner, sup["id"], invoice="BIG", total=9000)
    assert api_owner.post(url, json={"purchase_id": big["id"], "amount_rupees": 2500}).status_code == 422     # advance has 2400
    # payments and allocations share the bill's limit
    assert post(api_owner, f"/api/purchases/{b['id']}/payments", {"amount_rupees": 401}).status_code == 422
    assert post(api_owner, f"/api/purchases/{b['id']}/payments", {"amount_rupees": 400}).status_code == 201


def test_an_advance_only_applies_to_the_same_suppliers_bill(api_owner, sup):
    other = api_owner.post("/api/suppliers", json={"name": "Test Supplier B"}).json()
    b = bill(api_owner, other["id"], total=500)
    adv = post(api_owner, f"/api/suppliers/{sup['id']}/advances", {"amount_rupees": 500}).json()
    r = api_owner.post(f"/api/supplier-advances/{adv['id']}/allocations", json={"purchase_id": b["id"], "amount_rupees": 100})
    assert r.status_code == 422 and "same supplier" in r.json()["detail"]


def test_an_allocated_advance_cannot_be_voided_until_its_allocations_are(api_owner, sup):
    b = bill(api_owner, sup["id"], total=1000)
    adv = post(api_owner, f"/api/suppliers/{sup['id']}/advances", {"amount_rupees": 1000}).json()
    al = api_owner.post(f"/api/supplier-advances/{adv['id']}/allocations", json={"purchase_id": b["id"], "amount_rupees": 400}).json()
    assert api_owner.post(f"/api/supplier-advances/{adv['id']}/void", json={"reason": "x"}).status_code == 422
    assert api_owner.post(f"/api/advance-allocations/{al['id']}/void", json={"reason": "wrong bill"}).status_code == 200
    assert account(api_owner, sup["id"])["outstanding_paise"] == 100_000
    assert api_owner.post(f"/api/supplier-advances/{adv['id']}/void", json={"reason": "paid twice"}).status_code == 200
    assert account(api_owner, sup["id"])["advance_remaining_paise"] == 0


def test_the_account_shows_both_sides_and_the_net(api_owner, sup):
    bill(api_owner, sup["id"], total=5000)
    post(api_owner, f"/api/suppliers/{sup['id']}/advances", {"amount_rupees": 2000})
    acc = account(api_owner, sup["id"])
    assert (acc["outstanding_paise"], acc["advance_remaining_paise"], acc["net_paise"]) == (500_000, 200_000, 300_000)
    row = api_owner.get("/api/suppliers").json()["items"][0]
    assert row["outstanding_paise"] == 500_000 and row["advance_remaining_paise"] == 200_000


# ---------------------------------------------------------------- safety
def test_money_posts_need_an_idempotency_key_and_replay_once(api_owner, api_app, sup):
    b = bill(api_owner, sup["id"])
    url = f"/api/purchases/{b['id']}/payments"
    assert api_owner.post(url, json={"amount_rupees": 10}).status_code == 422
    h = {"Idempotency-Key": "pay-once"}
    a = api_owner.post(url, json={"amount_rupees": 10}, headers=h)
    again = api_owner.post(url, json={"amount_rupees": 10}, headers=h)
    assert a.status_code == 201 and again.json() == a.json() and count(api_app, "supplier_payments") == 1


def test_every_write_is_audited(api_owner, sup):
    b = bill(api_owner, sup["id"])
    post(api_owner, f"/api/purchases/{b['id']}/payments", {"amount_rupees": 10})
    entities = {r["entity"] for r in api_owner.get("/api/audit", params={"limit": 100}).json()["items"]}
    assert {"supplier", "purchase", "supplier_payment"} <= entities


def test_a_worker_cannot_touch_any_supplier_route(api_asst, api_owner, sup):
    b = bill(api_owner, sup["id"])
    for method, path in (("GET", "/api/suppliers"), ("GET", f"/api/suppliers/{sup['id']}"), ("GET", "/api/purchases"),
                         ("POST", "/api/suppliers"), ("POST", f"/api/suppliers/{sup['id']}/advances"),
                         ("POST", f"/api/purchases/{b['id']}/payments")):
        assert api_asst.request(method, path, json={}, headers={"Idempotency-Key": "w"}).status_code == 403, path


def test_bills_listing_filters_open_bills(api_owner, sup):
    a = bill(api_owner, sup["id"], total=100)
    bill(api_owner, sup["id"], invoice="INV-2", total=200)
    post(api_owner, f"/api/purchases/{a['id']}/payments", {"amount_rupees": 100})
    assert api_owner.get("/api/purchases").json()["total"] == 2
    open_ = api_owner.get("/api/purchases", params={"open_only": True}).json()
    assert open_["total"] == 1 and open_["items"][0]["invoice_no"] == "INV-2" and open_["items"][0]["supplier"] == "Test Supplier A"
