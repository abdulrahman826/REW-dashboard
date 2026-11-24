"""Finance engine (spec D.7-D.9): the operating profit statement, the cash flow and its bridge, the balances. A rich scenario
touches every kind of money event; the bridge must reconcile to the paisa over the whole range AND over any split of it."""
import itertools
from datetime import date
from decimal import Decimal

import pytest

from rinaaz import calc
from tests.test_authorization import EST, FORBIDDEN, leaked_keys
from tests.test_inventory import post

W = calc.plate_weight_kg(Decimal(96), Decimal(48), Decimal(2), 1, Decimal("7.85"))
START, END = "2026-01-01", "2030-12-31"
_n = itertools.count(1)


def key():
    return {"Idempotency-Key": f"fin-{next(_n)}"}


def half_up(x) -> int:
    from rinaaz.inventory import half_up as h
    return h(Decimal(x))


def sheet_item(c):
    mat = c.post("/api/inventory/materials", json={"name": "Test Mild Steel", "density": 7.85}).json()
    return c.post("/api/inventory/items", json={"material_id": mat["id"], "thickness_mm": 2, "length_in": 96, "width_in": 48}).json()


def running_order(c, customer="Test Customer A", advance=None, sell=200):
    est = c.post("/api/estimates", json={**EST, "sell_per_kg": sell, "customer_name": customer}).json()
    body = {"advance": {"amount_rupees": advance}} if advance else {}
    order = c.post(f"/api/estimates/{est['id']}/confirm", json=body, headers=key()).json()["order"]
    assert c.post(f"/api/jobs/{order['id']}/start").status_code == 200
    return order


def complete(c, order, kg, on):
    r = c.post(f"/api/jobs/{order['id']}/complete", json={"final_weight_kg": kg, "completed_on": on})
    assert r.status_code == 200, r.text
    return r.json()


def pay(c, order, rupees, on):
    r = c.post("/api/payments", json={"customer_id": order["customer_id"], "job_id": order["id"], "amount_rupees": rupees, "paid_on": on})
    assert r.status_code in (200, 201), r.text


def statement(c, start=START, end=END):
    r = c.get("/api/finance/statement", params={"start": start, "end": end})
    assert r.status_code == 200, r.text
    return r.json()


def cash(c, start=START, end=END):
    r = c.get("/api/finance/cash-flow", params={"start": start, "end": end})
    assert r.status_code == 200, r.text
    return r.json()


@pytest.fixture()
def world(api_owner):
    """A month of business: opening stock, a bill with freight, supplier payments and advance, three orders (one finished with
    an offcut, one with a shortage, one still in work), scrap, salary, expenses, damage, a cancelled order, drawings."""
    c = api_owner
    api_owner.put("/api/settings", json={"default_sheet_cost_per_kg": 70, "default_scrap_per_kg": 33})
    item = sheet_item(c)
    sess = c.post("/api/inventory/opening", json={"count_date": "2026-11-01"}).json()
    c.put(f"/api/inventory/opening/{sess['id']}/lines", json={"lines": [{"item_id": item["id"], "qty": 2, "unit_cost_rupees": 3400}]})
    c.post(f"/api/inventory/opening/{sess['id']}/finalize")
    sup = c.post("/api/suppliers", json={"name": "Test Supplier A"}).json()
    bill = post(c, "/api/purchases", {"supplier_id": sup["id"], "invoice_no": "F-1", "purchase_date": "2026-11-02",
                                      "bill_total_rupees": 36400, "additional_charges_rupees": 400}).json()
    post(c, f"/api/purchases/{bill['id']}/lines", {"lines": [{"item_id": item["id"], "billing_unit": "sheet", "billed_qty": 10,
                                                              "unit_price": 3600, "received_sheets": 10}]})
    for amount, on in ((20000, "2026-11-05"), (10000, "2026-11-06")):
        post(c, f"/api/purchases/{bill['id']}/payments", {"amount_rupees": amount, "paid_on": on})
    adv = post(c, f"/api/suppliers/{sup['id']}/advances", {"amount_rupees": 5000, "paid_on": "2026-11-03"}).json()
    c.post(f"/api/supplier-advances/{adv['id']}/allocations", json={"purchase_id": bill["id"], "amount_rupees": 2000, "allocated_on": "2026-11-07"})

    j1 = running_order(c, advance=1500)
    post(c, f"/api/jobs/{j1['id']}/issue", {"item_id": item["id"], "qty": 1, "moved_on": "2026-11-08"})
    post(c, f"/api/jobs/{j1['id']}/closeout", {"finished_weight_kg": 30, "moved_on": "2026-11-20", "leftovers": [
        {"kind": "offcut", "source_item_id": item["id"], "length_in": 20, "width_in": 12, "weight_measured_kg": 6},
        {"kind": "scrap", "weight_kg": 1.5}]})
    done1 = complete(c, j1, 42, "2026-11-20")
    pay(c, j1, done1["due_paise"] // 100, "2026-11-21")
    post(c, "/api/expenses", {"expense_date": "2026-11-12", "category_id": 8, "description": "Test delivery", "amount_rupees": 150,
                              "job_id": j1["id"], "paid": {"paid_on": "2026-11-12"}})

    j3 = running_order(c, customer="Test Customer C")               # still in work: its material is work in progress
    post(c, f"/api/jobs/{j3['id']}/issue", {"item_id": item["id"], "qty": 2, "moved_on": "2026-11-09"})

    j2 = running_order(c, customer="Test Customer B")               # 11 sheets left; attempts 12: a shortage of 1
    post(c, f"/api/jobs/{j2['id']}/issue", {"item_id": item["id"], "qty": 11, "moved_on": "2026-11-10"})
    sh = c.get(f"/api/jobs/{j2['id']}/material").json()["shortages"]
    assert sh and sh[0]["shortage_qty"] == 2                          # 12 sheets - 1 - 2 = 9 left; 11 attempted
    post(c, f"/api/inventory/shortages/{sh[0]['id']}/resolve", {"action": "owner_valuation", "qty": sh[0]["shortage_qty"], "reason": "quote",
                                                                 "unit_cost_rupees": 3500, "valuation_basis": "supplier quote"})
    post(c, f"/api/jobs/{j2['id']}/closeout", {"finished_weight_kg": 400, "moved_on": "2026-11-22", "leftovers": []})
    done2 = complete(c, j2, 400, "2026-11-22")
    pay(c, j2, done2["due_paise"] // 100 - 500, "2026-11-23")

    c.post("/api/scrap-sales", json={"sold_on": "2026-11-15", "weight_kg": 1, "amount_rupees": 600})
    worker = c.post("/api/workers", json={"name": "Test Worker A", "joined_on": "2026-01-01", "monthly_salary_rupees": 15000}).json()
    post(c, f"/api/workers/{worker['id']}/advances", {"amount_rupees": 3000, "paid_on": "2026-10-25"})
    period = c.post("/api/salary-periods/generate", json={"period": "2026-11"}).json()["created"][0]["id"]
    c.post(f"/api/salary-periods/{period}/adjustments", json={"kind": "bonus", "amount_rupees": 1000, "reason": "Diwali"})
    c.post(f"/api/salary-periods/{period}/recoveries", json={"amount_rupees": 3000})
    post(c, f"/api/salary-periods/{period}/payments", {"amount_rupees": 13000, "paid_on": "2026-11-28"})
    cats = {x["name"]: x["id"] for x in c.get("/api/expense-categories").json()["items"]}
    for name, amount, on in (("Electricity", 2500, "2026-11-10"), ("Rent", 8000, "2026-11-01"), ("Consumables", 1200, "2026-11-11")):
        post(c, "/api/expenses", {"expense_date": on, "category_id": cats[name], "description": f"Test {name}", "amount_rupees": amount,
                                  "paid": {"paid_on": on}})
    post(c, "/api/expenses", {"expense_date": "2026-11-14", "category_id": cats["Water"], "description": "Test water, unpaid", "amount_rupees": 400})
    offcut_item = next(i for i in c.get("/api/inventory/items").json()["items"] if i["kind"] == "offcut")
    post(c, "/api/inventory/adjustments", {"item_id": offcut_item["id"], "kind": "damage_general", "qty": 1, "reason": "damaged in storage",
                                           "moved_on": "2026-11-25"})
    post(c, "/api/drawings", {"amount_rupees": 10000, "drawn_on": "2026-11-26"})
    j4 = running_order(c, customer="Test Customer D", advance=1500)
    c.post(f"/api/jobs/{j4['id']}/cancel", json={"reason": "withdrew"})
    cid = j4["customer_id"]
    post(c, f"/api/customers/{cid}/refunds", {"amount_rupees": 400, "reason": "paid back", "refunded_on": "2026-11-27"})
    post(c, f"/api/customers/{cid}/forfeitures", {"amount_rupees": 500, "reason": "cancellation fee", "decided_on": "2026-11-27"})
    return dict(item=item, bill=bill, j1=j1, j2=j2, j3=j3, done1=done1, done2=done2, worker=worker)


# ---------------------------------------------------------------- the reconciliation identities (D.9)
def test_the_bridge_reconciles_to_the_paisa_over_the_whole_range(api_owner, world):
    cf = cash(api_owner)
    assert cf["bridge"]["unreconciled_paise"] == 0, cf["bridge"]
    assert cf["net_paise"] == cf["in"]["total_paise"] - cf["out"]["total_paise"] == cf["bridge"]["total_paise"]


@pytest.mark.parametrize("pivot", ["2026-01-01", "2026-11-01", "2026-11-03", "2026-11-08", "2026-11-12", "2026-11-20", "2026-11-22", "2026-11-26",
                                   "2026-12-01", "2030-01-01"])
def test_the_bridge_reconciles_for_both_halves_of_any_split(api_owner, world, pivot):
    for lo, hi in ((START, pivot), (pivot, END)):
        if lo < hi:
            assert cash(api_owner, lo, hi)["bridge"]["unreconciled_paise"] == 0, (lo, hi)


def test_a_split_period_adds_up_to_the_whole(api_owner, world):
    a, b, whole = statement(api_owner, START, "2026-11-15"), statement(api_owner, "2026-11-15", END), statement(api_owner)
    for k in ("revenue_paise", "material_cost_paise", "direct_job_costs_paise", "scrap_revenue_paise", "other_income_paise", "operating_profit_paise"):
        assert a[k] + b[k] == whole[k], k
    ca, cb, cw = cash(api_owner, START, "2026-11-15"), cash(api_owner, "2026-11-15", END), cash(api_owner)
    assert ca["net_paise"] + cb["net_paise"] == cw["net_paise"]


# ---------------------------------------------------------------- the statement lines
def test_the_statement_lines_follow_the_specification(api_owner, world):
    st = statement(api_owner)
    j1, j2 = world["done1"], world["done2"]
    assert st["revenue_paise"] == j1["amount_rupees"] * 100 + j2["amount_rupees"] * 100
    m1 = api_owner.get(f"/api/jobs/{world['j1']['id']}/material").json()["closeout"]["material_cost_paise"]
    m2 = api_owner.get(f"/api/jobs/{world['j2']['id']}/material").json()["closeout"]["material_cost_paise"]
    assert st["material_cost_paise"] == m1 + m2 and st["material_estimated_paise"] == 0
    assert st["direct_job_costs_paise"] == 15000 + 0 and st["direct_expenses_paise"] == 15000
    assert st["gross_profit_paise"] == st["revenue_paise"] - st["material_cost_paise"] - st["direct_job_costs_paise"]
    ops = st["operating_expenses"]
    assert (ops["salaries_paise"], ops["bonuses_paise"]) == (1500000, 100000)                  # from the salary ledger only
    cats = {c["name"]: c["amount_paise"] for c in ops["categories"]}
    assert cats == {"Electricity": 250000, "Rent": 800000, "Consumables": 120000, "Water": 40000}
    assert "Salaries" not in cats and "Bonuses" not in cats
    assert ops["general_damage_paise"] > 0 and ops["loss_on_cancelled_jobs_paise"] == 0
    assert ops["total_paise"] == 1500000 + 100000 + 1210000 + ops["general_damage_paise"]
    assert st["scrap_revenue_paise"] == 60000 and st["other_income_paise"] == 50000
    assert st["operating_profit_paise"] == st["gross_profit_paise"] + 60000 + 50000 - ops["total_paise"]
    assert st["owner_drawings_paise"] == 1000000 and st["retained_paise"] == st["operating_profit_paise"] - 1000000
    assert api_owner.get("/api/finance/statement", params={"start": END, "end": START}).status_code == 422


def test_material_cost_is_issued_less_offcuts_and_open_work_is_not_yet_a_cost(api_owner, world):
    st, bal = statement(api_owner), api_owner.get("/api/finance/balances").json()
    m1 = api_owner.get(f"/api/jobs/{world['j1']['id']}/material").json()
    offcut = m1["closeout"]["offcut_value_paise"]
    assert m1["closeout"]["material_cost_paise"] == 360000 - offcut
    assert bal["work_in_progress_paise"] == 720000                                 # the two sheets issued to the order still in work
    j2 = api_owner.get(f"/api/jobs/{world['j2']['id']}/material").json()
    assert j2["closeout"]["status"] == "final" and j2["open_shortage_qty"] == 0
    assert st["material_cost_paise"] == (360000 - offcut) + j2["closeout"]["material_cost_paise"]


def test_orders_without_recorded_material_use_the_flagged_estimate_and_the_bridge_still_reconciles(api_owner):
    api_owner.put("/api/settings", json={"default_sheet_cost_per_kg": 70, "default_scrap_per_kg": 33})
    job = api_owner.post("/api/jobs", json={"width_in": 12, "height_in": 48, "thickness_mm": 2, "pieces": 2, "weight_kg": 10, "price_per_kg": 145,
                                            "density": 7.9, "customer_name": "Test Customer A", "order_date": "2026-11-05"}).json()
    st = statement(api_owner)
    assert st["material_estimated_paise"] == half_up(Decimal(str(job["sheet_cost"])) * 100) > 0
    assert st["material_cost_paise"] == st["material_estimated_paise"] and st["provisional"] is True
    assert "rate-based estimate" in st["provisional_reasons"][0]
    assert cash(api_owner)["bridge"]["unreconciled_paise"] == 0


# ---------------------------------------------------------------- double counting (D.9 rule 12) and legacy figures
def test_nothing_is_counted_twice(api_owner, world):
    st, cf = statement(api_owner), cash(api_owner)
    exp = api_owner.get("/api/expenses").json()["totals"]["amount_paise"]
    categories = sum(c["amount_paise"] for c in st["operating_expenses"]["categories"]) + st["direct_expenses_paise"]
    assert categories == exp                                                       # every expense appears once
    assert cf["out"]["supplier_payments_paise"] == 3000000 and cf["out"]["supplier_advances_paise"] == 500000
    assert cf["out"]["salary_payments_paise"] == 1300000 and cf["out"]["worker_advances_paise"] == 300000
    assert cf["out"]["owner_drawings_paise"] == 1000000 and cf["out"]["customer_refunds_paise"] == 40000
    assert cf["in"]["scrap_sales_paise"] == 60000
    paid_exp = cf["out"]["direct_job_costs_paise"] + cf["out"]["operating_expenses_paise"]
    assert paid_exp == exp - 40000                                                 # the unpaid water bill is not cash yet


def test_voids_leave_no_trace_and_the_bridge_still_reconciles(api_owner, world):
    before = cash(api_owner)
    pays = api_owner.get(f"/api/suppliers/{api_owner.get('/api/suppliers').json()['items'][0]['id']}").json()["payments"]
    api_owner.post(f"/api/supplier-payments/{pays[0]['id']}/void", json={"reason": "wrong bill"})
    after = cash(api_owner)
    assert after["out"]["supplier_payments_paise"] == before["out"]["supplier_payments_paise"] - pays[0]["amount_paise"]
    assert after["bridge"]["unreconciled_paise"] == 0
    exp = api_owner.get("/api/expenses").json()["items"][0]
    api_owner.post(f"/api/expenses/{exp['id']}/void", json={"reason": "duplicate"})
    assert cash(api_owner)["bridge"]["unreconciled_paise"] == 0 and statement(api_owner)["operating_profit_paise"] != 0


def test_voiding_a_bill_with_stock_leaves_no_trace_in_any_period(api_owner):
    item = sheet_item(api_owner)
    sup = api_owner.post("/api/suppliers", json={"name": "Test Supplier A"}).json()
    b = post(api_owner, "/api/purchases", {"supplier_id": sup["id"], "invoice_no": "V-1", "purchase_date": "2026-11-02", "bill_total_rupees": 4000}).json()
    post(api_owner, f"/api/purchases/{b['id']}/lines", {"lines": [{"item_id": item["id"], "billing_unit": "sheet", "billed_qty": 2,
                                                                  "unit_price": 2000, "received_sheets": 2}]})
    assert api_owner.post(f"/api/purchases/{b['id']}/void", json={"reason": "entered twice"}).status_code == 200
    for lo, hi in ((START, END), (START, "2026-11-10"), ("2026-11-10", END)):
        assert cash(api_owner, lo, hi)["bridge"]["unreconciled_paise"] == 0
    assert api_owner.get("/api/finance/balances").json()["stock_value_paise"] == 0


def test_the_legacy_report_figures_are_unchanged_by_the_finance_engine(api_owner, world):
    s = api_owner.get("/api/reports/summary", params={"start": "2026-11-01", "end": "2026-12-01"}).json()
    st = statement(api_owner, "2026-11-01", "2026-12-01")
    assert s["billed_paise"] == st["revenue_paise"]                                # revenue is the bills of the existing report
    assert s["scrap_sold"]["amount_paise"] == st["scrap_revenue_paise"]


# ---------------------------------------------------------------- balances and access
def test_balances_show_what_is_owed_and_held(api_owner, world):
    b = api_owner.get("/api/finance/balances").json()
    assert b["supplier_payable_paise"] == 3640000 - 3000000 - 200000                   # bill less payments less the advance applied
    assert b["supplier_advances_paise"] == 300000
    assert b["salary_payable_paise"] == 0 and b["worker_advances_paise"] == 0
    assert b["unpaid_expenses_paise"] == 40000
    assert b["customer_credit_paise"] == 150000 - 40000 - 50000                          # cancelled advance less refund less forfeiture
    listing = api_owner.get("/api/inventory/items").json()
    assert b["stock_value_paise"] == listing["total_value_paise"]


def test_a_worker_cannot_reach_any_finance_route_and_the_dashboard_has_no_profit(api_asst, api_owner, world):
    for path in ("/api/finance/statement?start=2026-11-01&end=2026-12-01", "/api/finance/cash-flow?start=2026-11-01&end=2026-12-01",
                 "/api/finance/balances"):
        r = api_asst.get(path)
        assert r.status_code == 403 and set(r.json()) == {"detail"}
    dash = api_asst.get("/api/dashboard").json()
    assert leaked_keys(dash) == set() and "operating_profit_paise" not in str(dash)
    assert not (FORBIDDEN & {k for k in dash})
