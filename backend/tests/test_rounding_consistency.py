"""D-6/P-1/P-2: bills are rounded half-up to whole rupees once, and every surface shows that same amount;
profit is taken from the rounded billed amount; unsold scrap is never realized profit.

Boundary orders: price x weight is a tie (.5), just below (.4999...), just above, and zero-ish."""
from decimal import Decimal as D

import pytest

from tests.test_exports import book, table, vals

RATES = dict(sheet_cost_per_kg=70, scrap_per_kg=33, density=7.9)
SIZE = dict(width_in=12, height_in=48, thickness_mm=2, pieces=2)          # sheet weight 11.742944256 kg

# (price per kg, measured kg, exact product, expected whole-rupee bill under half-up)
CASES = [
    ("145", "9.5", "1377.5", 1378),        # tie rounds UP
    ("3", "2.5", "7.5", 8),                # tie rounds UP (not banker's rounding: 7.5 -> 8, and below 6.5 -> 7)
    ("3", "2.1666", "6.4998", 6),          # just below .5 rounds down
    ("3", "2.1667", "6.5001", 7),          # just above .5 rounds up
    ("100", "0.005", "0.5", 1),            # smallest tie
    ("7", "0.25", "1.75", 2),
    ("145", "10", "1450", 1450),           # exact whole rupees unchanged
]


def make(client, price, kg, name="Test Customer A", **extra):
    r = client.post("/api/jobs", json={"customer_name": name, "order_date": "2026-10-21", **SIZE, "weight_kg": kg,
                                       "price_per_kg": price, **RATES, **extra})
    assert r.status_code == 201, r.text
    return r.json()


@pytest.mark.parametrize("price,kg,exact,rupees", CASES)
def test_order_amount_is_half_up_on_every_read_path(api_owner, price, kg, exact, rupees):
    assert D(price) * D(kg) == D(exact)
    job = make(api_owner, price, kg)
    assert job["amount_rupees"] == rupees
    assert api_owner.get(f"/api/jobs/{job['id']}").json()["amount_rupees"] == rupees
    assert api_owner.get("/api/jobs").json()["items"][0]["amount_rupees"] == rupees
    preview = api_owner.post("/api/calc/order", json={**SIZE, "weight_kg": kg, "price_per_kg": price, **RATES}).json()
    assert preview["amount_rupees"] == rupees                              # the live panel equals the saved bill


@pytest.mark.parametrize("price,kg,exact,rupees", CASES)
def test_profit_is_taken_from_the_rounded_billed_amount(api_owner, price, kg, exact, rupees):
    job = make(api_owner, price, kg)
    cost = D(str(job["sheet_cost"]))
    assert D(str(job["margin"])) == pytest.approx(D(rupees) - cost, abs=D("1e-9"))   # margin = billed - sheet cost
    unrounded_margin = D(exact) - cost
    assert abs(D(str(job["margin"])) - unrounded_margin) <= D("0.5")        # documented bound (P-2)


def test_the_tie_changes_margin_by_exactly_the_rounding_difference(api_owner):
    job = make(api_owner, "145", "9.5")                                      # 1377.5 -> 1378
    cost = D(str(job["sheet_cost"]))
    assert D(str(job["margin"])) - (D("1377.5") - cost) == pytest.approx(D("0.5"), abs=D("1e-9"))


def test_payment_of_the_rounded_bill_settles_it_exactly(api_owner):
    job = make(api_owner, "145", "9.5")                                      # bill Rs 1,378 (not 1,377.50)
    r = api_owner.post("/api/payments", json={"customer_id": job["customer_id"], "job_id": job["id"],
                                              "amount_rupees": 1378})
    assert r.status_code == 201 and r.json()["credit_created_paise"] == 0
    after = api_owner.get(f"/api/jobs/{job['id']}").json()
    assert (after["status"], after["paid_paise"], after["due_paise"]) == ("PAID", 137_800, 0)
    assert api_owner.get("/api/dues").json()["items"] == []


@pytest.mark.parametrize("bad", [1377.5, "1377.50", 0, -5])
def test_payments_are_whole_rupees_only(api_owner, bad):
    job = make(api_owner, "145", "9.5")
    r = api_owner.post("/api/payments", json={"customer_id": job["customer_id"], "amount_rupees": bad})
    assert r.status_code == 422, r.text


def test_reports_dashboard_and_exports_use_the_same_rounded_amounts(api_owner, api_asst):
    jobs = [make(api_owner, p, kg, name=f"Test Customer {i}") for i, (p, kg, _e, _r) in enumerate(CASES)]
    total_rupees = sum(r for *_x, r in CASES)
    q = {"start": "2026-10-01", "end": "2026-11-01"}
    s = api_owner.get("/api/reports/summary", params=q).json()
    assert s["billed_paise"] == s["income_paise"] == total_rupees * 100        # whole rupees, no paise remainders
    assert s["billed_paise"] % 100 == 0
    series = api_owner.get("/api/reports/series", params={**q, "granularity": "month"}).json()
    assert sum(x["billed_paise"] for x in series) == s["billed_paise"]
    dash = api_owner.get("/api/dashboard").json()
    assert dash["outstanding_total_paise"] == total_rupees * 100
    # the owner's margin total is the sum of (rounded bill - sheet cost) of every order
    assert D(str(s["margin"])) == pytest.approx(sum(D(str(j["margin"])) for j in jobs), abs=D("1e-6"))
    # exports show the same whole-rupee amounts, as numbers
    ws = book(api_owner.get("/api/export/orders.xlsx"))
    _h, body, _t = table(ws)
    assert sorted(vals(r)["Amount"] for r in body) == sorted(float(r) for *_x, r in CASES)
    ws = book(api_owner.get("/api/export/dues.xlsx"))
    _h, body, _t = table(ws)
    assert sum(float(vals(r)["Outstanding"]) for r in body) == float(total_rupees)
    # the assistant sees the same bills but no financial internals
    mine = api_asst.get("/api/jobs").json()["items"]
    assert sorted(j["amount_rupees"] for j in mine) == sorted(r for *_x, r in CASES)
    for j in mine:
        assert not ({"margin", "profit", "excel_profit", "est_scrap_value", "sheet_cost"} & j.keys())


def test_unsold_scrap_is_not_profit_until_a_sale_is_recorded(api_owner):
    make(api_owner, "145", "10")                                             # waste 1.743 kg, estimate Rs 57.52
    q = {"start": "2026-10-01", "end": "2026-11-01"}
    before = api_owner.get("/api/reports/summary", params=q).json()
    assert before["scrap_sold"] == {"weight_kg": 0, "amount_paise": 0}
    assert before["profit"] == before["margin"]                              # nothing realized yet
    assert D(str(before["est_unsold_scrap_value"])) == pytest.approx(D("57.517160448"), abs=D("1e-9"))
    sale = api_owner.post("/api/scrap-sales", json={"sold_on": "2026-10-22", "weight_kg": 1.5, "amount_rupees": 90})
    assert sale.status_code == 201
    after = api_owner.get("/api/reports/summary", params=q).json()
    assert after["scrap_sold"]["amount_paise"] == 9000
    assert D(str(after["profit"])) == D(str(after["margin"])) + 90           # only the recorded sale counts
    assert D(str(after["est_unsold_scrap_value"])) == D(str(before["est_unsold_scrap_value"]))   # estimate unchanged
    void = api_owner.post(f"/api/scrap-sales/{sale.json()['id']}/void", json={"reason": "entered by mistake"})
    assert void.status_code == 200
    reverted = api_owner.get("/api/reports/summary", params=q).json()
    assert D(str(reverted["profit"])) == D(str(reverted["margin"]))          # a voided sale is not revenue
