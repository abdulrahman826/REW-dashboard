"""Inventory (spec C.5, D.4): items, the append-only ledger, weighted-average cost, opening stock, supplier-bill lines,
adjustments and counts. Exact paise throughout."""
import itertools
import sqlite3
from decimal import Decimal

import pytest

from rinaaz import calc
from tests.test_authorization import leaked_keys

_n = itertools.count(1)


def post(c, path, body=None):
    return c.post(path, json=body or {}, headers={"Idempotency-Key": f"inv-{next(_n)}"})


def db(app):
    return sqlite3.connect(str(app.state.engine.url.database))


@pytest.fixture()
def mat(api_owner):
    return api_owner.post("/api/inventory/materials", json={"name": "Test Mild Steel", "density": 7.85}).json()


@pytest.fixture()
def item(api_owner, mat):
    r = api_owner.post("/api/inventory/items", json={"material_id": mat["id"], "thickness_mm": 2, "length_in": 96, "width_in": 48})
    assert r.status_code == 201, r.text
    return r.json()


@pytest.fixture()
def sup(api_owner):
    return api_owner.post("/api/suppliers", json={"name": "Test Supplier A"}).json()


def bill(c, sup, invoice, total, **extra):
    r = post(c, "/api/purchases", {"supplier_id": sup["id"], "invoice_no": invoice, "purchase_date": "2026-11-01",
                                   "bill_total_rupees": total, **extra})
    assert r.status_code == 201, r.text
    return r.json()


def line(item, qty=1, price=1000, unit="sheet", billed=None, **extra):
    return {"item_id": item["id"], "billing_unit": unit, "billed_qty": billed if billed is not None else qty,
            "unit_price": price, "received_sheets": qty, **extra}


def buy(c, sup, item, invoice, qty, total, **extra):
    b = bill(c, sup, invoice, total)
    r = post(c, f"/api/purchases/{b['id']}/lines", {"lines": [line(item, qty, str(Decimal(total) / qty), line_amount_rupees=str(total), **extra)]})
    assert r.status_code == 201, r.text
    return b, r.json()["items"][0]


def stock(c, item):
    return c.get(f"/api/inventory/items/{item['id']}").json()


# ---------------------------------------------------------------- materials and items
def test_materials_are_unique_and_keep_a_density_trail_without_changing_old_figures(api_owner, api_app, mat, item, sup):
    assert api_owner.post("/api/inventory/materials", json={"name": "test mild STEEL", "density": 8}).status_code == 409
    b, ln = buy(api_owner, sup, item, "M-1", 2, 4000)
    assert float(ln["density_used"]) == 7.85
    assert float(api_owner.post(f"/api/inventory/materials/{mat['id']}/density", json={"density": 8.0}).json()["density"]) == 8.0
    again = api_owner.get(f"/api/purchases/{b['id']}/lines").json()["items"][0]
    assert float(again["density_used"]) == 7.85 and again["weight_calc_kg"] == ln["weight_calc_kg"]     # the old figure never moves
    con = db(api_app)
    assert con.execute("SELECT count(*) FROM material_density_history WHERE material_id=?", (mat["id"],)).fetchone()[0] == 2
    with pytest.raises(sqlite3.DatabaseError, match="append-only"):
        con.execute("UPDATE material_density_history SET density='1'")
    con.close()


def test_items_are_distinct_by_material_thickness_size_and_kind_and_dimensions_are_canonical(api_owner, mat, item):
    same = {"material_id": mat["id"], "thickness_mm": "2.0", "length_in": "96.00", "width_in": 48}
    assert api_owner.post("/api/inventory/items", json=same).status_code == 409           # 2.0 is 2
    assert api_owner.post("/api/inventory/items", json={**same, "thickness_mm": 3}).status_code == 201
    assert api_owner.post("/api/inventory/items", json={**same, "kind": "offcut"}).status_code == 201
    other = api_owner.post("/api/inventory/materials", json={"name": "Test Stainless", "density": 8}).json()
    assert api_owner.post("/api/inventory/items", json={**same, "material_id": other["id"]}).status_code == 201
    assert item["label"] == "Test Mild Steel 2 mm 96 x 48 in"
    for bad in ({"thickness_mm": 0}, {"length_in": -1}, {"width_in": 0}, {"material_id": 999}):
        assert api_owner.post("/api/inventory/items", json={**same, "thickness_mm": 5, **bad}).status_code in (404, 422)


def test_the_index_allows_many_irregular_items_of_one_size_but_not_regular_ones(api_owner, api_app, mat, item):
    con = db(api_app)
    ins = ("INSERT INTO inventory_items (material_id, thickness_mm, length_in, width_in, kind, label, irregular, active, created_at) "
           "VALUES (?, '2', '10', '10', 'offcut', 'x', ?, 1, '2026-11-01 00:00:00')")
    con.execute(ins, (mat["id"], 1)); con.execute(ins, (mat["id"], 1))
    con.execute(ins, (mat["id"], 0))
    with pytest.raises(sqlite3.IntegrityError):
        con.execute(ins, (mat["id"], 0))
    con.close()


# ---------------------------------------------------------------- purchase lines, landed cost, weighted average
def test_landed_cost_shares_charges_exactly_and_the_ledger_value_equals_the_bill(api_owner, api_app, mat, item, sup):
    other = api_owner.post("/api/inventory/items", json={"material_id": mat["id"], "thickness_mm": 3, "length_in": 96, "width_in": 48}).json()
    b = bill(api_owner, sup, "L-1", "1000.01", additional_charges_rupees="100.01")      # lines 900.00 + charges 100.01
    r = post(api_owner, f"/api/purchases/{b['id']}/lines", {"lines": [line(item, 3, 100), line(other, 5, 120)]})
    assert r.status_code == 201, r.text
    a, c = r.json()["items"]
    assert a["line_amount_paise"] == 30000 and c["line_amount_paise"] == 60000
    assert a["allocated_charges_paise"] + c["allocated_charges_paise"] == 10001           # nothing lost, nothing invented
    assert (a["allocated_charges_paise"], c["allocated_charges_paise"]) == (3334, 6667)  # largest remainder
    assert a["landed_cost_paise"] == 33334 and a["cost_per_sheet_paise"] == 11111
    st = stock(api_owner, item)
    assert st["on_hand"] == 3 and st["value_paise"] == 33334 and st["unpriced_qty"] == 0
    assert api_owner.get("/api/inventory/items").json()["total_value_paise"] == 100001


def test_weighted_average_across_purchases_and_issue_at_the_average(api_owner, item, sup):
    buy(api_owner, sup, item, "W-1", 2, 2000)                         # 2 @ 1000
    buy(api_owner, sup, item, "W-2", 1, 1300)                         # 1 @ 1300 -> 3 sheets worth 3300, average 1100
    st = stock(api_owner, item)
    assert (st["on_hand"], st["value_paise"], st["average_cost_paise"]) == (3, 330000, 110000)
    r = post(api_owner, "/api/inventory/adjustments", {"item_id": item["id"], "kind": "minus", "qty": 2, "reason": "used"})
    mv = r.json()["movements"][0]
    assert mv["qty"] == -2 and mv["total_cost_paise"] == -220000                           # 2 x 1100
    st = stock(api_owner, item)
    assert (st["on_hand"], st["value_paise"]) == (1, 110000)                               # the average is unchanged
    post(api_owner, "/api/inventory/adjustments", {"item_id": item["id"], "kind": "minus", "qty": 1, "reason": "used"})
    st = stock(api_owner, item)
    assert (st["on_hand"], st["value_paise"]) == (0, 0)                                    # the last unit clears the remainder


def test_the_remainder_of_an_uneven_average_is_never_lost(api_owner, item, sup):
    buy(api_owner, sup, item, "R-1", 3, 100)                          # 3 sheets worth Rs 100 (33.33 each)
    values = []
    for _ in range(3):
        mv = post(api_owner, "/api/inventory/adjustments", {"item_id": item["id"], "kind": "minus", "qty": 1, "reason": "x"}).json()["movements"][0]
        values.append(mv["total_cost_paise"])
    assert sum(values) == -10000 and stock(api_owner, item)["value_paise"] == 0


def test_kg_billing_computes_the_line_amount_and_an_invoice_figure_can_override_it(api_owner, item, sup):
    b = bill(api_owner, sup, "K-1", "1573.17")
    r = post(api_owner, f"/api/purchases/{b['id']}/lines", {"lines": [line(item, 2, "61.5", unit="kg", billed="25.58")]})
    ln = r.json()["items"][0]
    assert ln["billing_unit"] == "kg" and ln["line_amount_paise"] == 157317             # 25.58 kg x 61.5 = 1573.17
    b2 = bill(api_owner, sup, "K-2", "1573.00")
    ok = post(api_owner, f"/api/purchases/{b2['id']}/lines", {"lines": [line(item, 2, "61.5", unit="kg", billed="25.58", line_amount_rupees="1573.00")]})
    assert ok.status_code == 201 and ok.json()["items"][0]["line_amount_paise"] == 157300


def test_lines_must_equal_the_bill_total_and_a_bill_takes_its_lines_once(api_owner, item, sup):
    b = bill(api_owner, sup, "T-1", 5000)
    bad = post(api_owner, f"/api/purchases/{b['id']}/lines", {"lines": [line(item, 2, 1000)]})
    assert bad.status_code == 422 and "must equal the bill total" in bad.json()["detail"]
    assert stock(api_owner, item)["on_hand"] == 0                                           # nothing was written
    assert post(api_owner, f"/api/purchases/{b['id']}/lines", {"lines": [line(item, 5, 1000)]}).status_code == 201
    assert post(api_owner, f"/api/purchases/{b['id']}/lines", {"lines": [line(item, 5, 1000)]}).status_code == 409
    assert api_owner.get(f"/api/purchases/{b['id']}/lines").json()["items"][0]["item"] == item["label"]


def test_calculated_weight_uses_the_plate_formula_and_a_measured_weight_is_kept(api_owner, item, sup):
    b = bill(api_owner, sup, "G-1", 3000)
    ln = post(api_owner, f"/api/purchases/{b['id']}/lines", {"lines": [line(item, 3, 1000, weight_measured_kg="412.5")]}).json()["items"][0]
    expected = calc.plate_weight_kg(Decimal(96), Decimal(48), Decimal(2), 3, Decimal("7.85"))
    assert float(ln["weight_calc_kg"]) == pytest.approx(float(expected))
    assert ln["weight_basis"] == "measured" and float(ln["weight_measured_kg"]) == 412.5 and ln["estimated_weight"] is False
    b2 = bill(api_owner, sup, "G-2", 1000)
    plain = post(api_owner, f"/api/purchases/{b2['id']}/lines", {"lines": [line(item, 1, 1000)]}).json()["items"][0]
    assert plain["weight_basis"] == "calculated" and plain["estimated_weight"] is True


def test_voiding_a_bill_takes_its_sheets_back_only_while_they_are_all_in_stock(api_owner, item, sup):
    b, _ = buy(api_owner, sup, item, "V-1", 4, 4000)
    post(api_owner, "/api/inventory/adjustments", {"item_id": item["id"], "kind": "minus", "qty": 1, "reason": "used"})
    refuse = api_owner.post(f"/api/purchases/{b['id']}/void", json={"reason": "wrong"})
    assert refuse.status_code == 422 and "used or adjusted" in refuse.json()["detail"]
    post(api_owner, "/api/inventory/adjustments", {"item_id": item["id"], "kind": "plus", "qty": 1, "reason": "back"})
    ok = api_owner.post(f"/api/purchases/{b['id']}/void", json={"reason": "wrong"})
    assert ok.status_code == 200
    st = stock(api_owner, item)
    assert st["on_hand"] == 0 and st["value_paise"] == 0
    kinds = [m["type"] for m in st["movements"]]
    assert "purchase_reversal" in kinds


# ---------------------------------------------------------------- opening stock
def test_opening_stock_finalizes_once_priced_and_unpriced_and_is_then_read_only(api_owner, api_app, mat, item):
    unpriced = api_owner.post("/api/inventory/items", json={"material_id": mat["id"], "thickness_mm": 3, "length_in": 96, "width_in": 48}).json()
    sess = api_owner.post("/api/inventory/opening", json={"count_date": "2026-11-01"}).json()
    assert api_owner.post("/api/inventory/opening", json={"count_date": "2026-11-01"}).status_code == 409      # one draft only
    assert api_owner.post(f"/api/inventory/opening/{sess['id']}/finalize").status_code == 422                 # empty
    put = api_owner.put(f"/api/inventory/opening/{sess['id']}/lines", json={"lines": [
        {"item_id": item["id"], "qty": 4, "unit_cost_rupees": "1500.50"}, {"item_id": unpriced["id"], "qty": 2}]})
    assert put.status_code == 200 and [l["priced"] for l in put.json()["lines"]] == [True, False]
    assert stock(api_owner, item)["on_hand"] == 0                                           # a draft moves nothing
    fin = api_owner.post(f"/api/inventory/opening/{sess['id']}/finalize")
    assert fin.status_code == 200 and fin.json()["status"] == "finalized"
    a, u = stock(api_owner, item), stock(api_owner, unpriced)
    assert (a["on_hand"], a["value_paise"], a["unpriced_qty"]) == (4, 600200, 0)
    assert (u["on_hand"], u["value_paise"], u["unpriced_qty"], u["average_cost_paise"]) == (2, 0, 2, None)
    assert api_owner.post(f"/api/inventory/opening/{sess['id']}/finalize").status_code == 422
    assert api_owner.put(f"/api/inventory/opening/{sess['id']}/lines", json={"lines": []}).status_code == 422
    assert api_owner.post("/api/inventory/opening", json={"count_date": "2026-11-02"}).status_code == 422
    con = db(api_app)
    for sql in ("UPDATE opening_stock_sessions SET note='x'", "DELETE FROM opening_stock_sessions", "UPDATE opening_stock_lines SET qty=9",
                "DELETE FROM opening_stock_lines"):
        with pytest.raises(sqlite3.DatabaseError, match="finalized opening stock"):
            con.execute(sql)
    con.close()


def test_issuing_unpriced_stock_takes_priced_units_first_and_leaves_the_rest_unpriced(api_owner, mat, item, sup):
    sess = api_owner.post("/api/inventory/opening", json={"count_date": "2026-11-01"}).json()
    api_owner.put(f"/api/inventory/opening/{sess['id']}/lines", json={"lines": [{"item_id": item["id"], "qty": 2}]})
    api_owner.post(f"/api/inventory/opening/{sess['id']}/finalize")
    buy(api_owner, sup, item, "U-1", 1, 900)                                                # 1 priced + 2 unpriced
    r = post(api_owner, "/api/inventory/adjustments", {"item_id": item["id"], "kind": "minus", "qty": 2, "reason": "used"}).json()["movements"]
    assert [(m["qty"], m["cost_status"], m["total_cost_paise"]) for m in r] == [(-1, "priced", -90000), (-1, "unpriced", None)]
    st = stock(api_owner, item)
    assert (st["on_hand"], st["unpriced_qty"], st["value_paise"]) == (1, 1, 0)


# ---------------------------------------------------------------- adjustments and counts
def test_adjustments_need_a_reason_never_go_below_zero_and_price_found_stock(api_owner, api_app, item, sup):
    buy(api_owner, sup, item, "A-1", 2, 2000)
    url = "/api/inventory/adjustments"
    assert post(api_owner, url, {"item_id": item["id"], "kind": "minus", "qty": 1, "reason": " "}).status_code == 422
    over = post(api_owner, url, {"item_id": item["id"], "kind": "minus", "qty": 3, "reason": "x"})
    assert over.status_code == 422 and "only 2 in stock" in over.json()["detail"]
    found = post(api_owner, url, {"item_id": item["id"], "kind": "plus", "qty": 1, "reason": "found behind rack"}).json()["movements"][0]
    assert found["total_cost_paise"] == 100000 and found["unit_cost_paise"] == 100000        # priced at the average
    owner_cost = post(api_owner, url, {"item_id": item["id"], "kind": "plus", "qty": 1, "reason": "gift", "unit_cost_rupees": "500"}).json()["movements"][0]
    assert owner_cost["total_cost_paise"] == 50000
    dmg = post(api_owner, url, {"item_id": item["id"], "kind": "damage_general", "qty": 1, "reason": "dropped"}).json()["movements"][0]
    assert dmg["type"] == "damage_general" and dmg["total_cost_paise"] < 0
    assert post(api_owner, url, {"item_id": item["id"], "kind": "minus", "qty": 1, "reason": "x", "unit_cost_rupees": 5}).status_code == 422
    con = db(api_app)
    with pytest.raises(sqlite3.DatabaseError, match="stock cannot go below zero"):     # also from raw SQL
        con.execute("INSERT INTO stock_movements (item_id, moved_on, type, qty, cost_status, created_by, created_at) "
                    "VALUES (?, '2026-11-02', 'adjust_minus', -99, 'unpriced', 1, '2026-11-02 00:00:00')", (item["id"],))
    with pytest.raises(sqlite3.DatabaseError, match="append-only"):
        con.execute("UPDATE stock_movements SET qty=1")
    with pytest.raises(sqlite3.DatabaseError, match="append-only"):
        con.execute("DELETE FROM stock_movements")
    con.close()


def test_a_count_stores_the_expected_quantity_and_corrects_only_differences_with_a_reason(api_owner, item, sup):
    buy(api_owner, sup, item, "C-1", 5, 5000)
    no_reason = post(api_owner, "/api/inventory/counts", {"lines": [{"item_id": item["id"], "counted_qty": 3}]})
    assert no_reason.status_code == 422 and stock(api_owner, item)["on_hand"] == 5
    short = post(api_owner, "/api/inventory/counts", {"lines": [{"item_id": item["id"], "counted_qty": 3, "reason": "two missing"}]}).json()
    assert short["lines"][0] == {"item_id": item["id"], "item": item["label"], "expected_qty": 5, "counted_qty": 3,
                                 "variance_qty": -2, "reason": "two missing"}
    st = stock(api_owner, item)
    assert (st["on_hand"], st["value_paise"]) == (3, 300000)
    exact = post(api_owner, "/api/inventory/counts", {"lines": [{"item_id": item["id"], "counted_qty": 3}]}).json()
    assert exact["lines"][0]["variance_qty"] == 0
    types = [m["type"] for m in stock(api_owner, item)["movements"]]
    assert types.count("count_correction") == 1
    more = post(api_owner, "/api/inventory/counts", {"lines": [{"item_id": item["id"], "counted_qty": 4, "reason": "found one"}]})
    assert stock(api_owner, item)["on_hand"] == 4
    assert api_owner.get(f"/api/inventory/counts/{more.json()['id']}").json()["lines"][0]["variance_qty"] == 1
    dup = post(api_owner, "/api/inventory/counts", {"lines": [{"item_id": item["id"], "counted_qty": 1, "reason": "x"},
                                                              {"item_id": item["id"], "counted_qty": 2, "reason": "x"}]})
    assert dup.status_code == 422


def test_low_stock_flags_per_item_and_filters(api_owner, mat, item, sup):
    api_owner.patch(f"/api/inventory/items/{item['id']}", json={"min_stock_qty": 3})
    other = api_owner.post("/api/inventory/items", json={"material_id": mat["id"], "thickness_mm": 3, "length_in": 96, "width_in": 48, "min_stock_qty": 1}).json()
    buy(api_owner, sup, other, "S-1", 5, 5000)
    items = {i["label"]: i for i in api_owner.get("/api/inventory/items").json()["items"]}
    assert items[item["label"]]["low"] is True and items[other["label"]]["low"] is False
    assert [i["label"] for i in api_owner.get("/api/inventory/items", params={"low_only": True}).json()["items"]] == [item["label"]]
    assert api_owner.patch(f"/api/inventory/items/{other['id']}", json={"active": False}).status_code == 422       # still has stock


# ---------------------------------------------------------------- what a worker may see
def test_a_worker_sees_names_quantities_and_low_stock_only(api_asst, api_owner, item, sup):
    buy(api_owner, sup, item, "X-1", 2, 2000)
    lst = api_asst.get("/api/inventory/items")
    assert lst.status_code == 200 and set(lst.json()) == {"items", "total"}
    row = lst.json()["items"][0]
    assert row["on_hand"] == 2 and not ({"value_paise", "average_cost_paise", "unpriced_qty", "irregular"} & set(row))
    detail = api_asst.get(f"/api/inventory/items/{item['id']}").json()
    assert "movements" not in detail and leaked_keys(detail) == set() and leaked_keys(lst.json()) == set()
    for method, path in (("GET", "/api/inventory/movements"), ("GET", "/api/inventory/materials"), ("GET", "/api/inventory/counts"),
                         ("GET", "/api/inventory/opening"), ("GET", "/api/purchases/1/lines"), ("POST", "/api/inventory/adjustments")):
        assert api_asst.request(method, path, json={}, headers={"Idempotency-Key": "w"}).status_code == 403, path


def test_every_stock_write_is_audited(api_owner, item, sup):
    buy(api_owner, sup, item, "Z-1", 1, 1000)
    entities = {r["entity"] for r in api_owner.get("/api/audit", params={"limit": 200}).json()["items"]}
    assert {"material", "inventory_item", "purchase_line", "stock_movement"} <= entities
