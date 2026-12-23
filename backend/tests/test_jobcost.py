"""Material for a job (spec C.5a-C.5c, D.4): issue, shortages, closeout with weight-share offcut value, scrap, damage,
owner resolution and reclassification. Exact paise."""
import itertools
import sqlite3
from decimal import Decimal

import pytest

from rinaaz import calc
from tests.test_authorization import EST, leaked_keys
from tests.test_inventory import buy, db, item, mat, post, stock, sup  # noqa: F401  (fixtures and helpers)

_n = itertools.count(1)
W = calc.plate_weight_kg(Decimal(96), Decimal(48), Decimal(2), 1, Decimal("7.85"))      # one sheet, kg


def half_up(x) -> int:
    return inv_half_up(Decimal(x))


def inv_half_up(x: Decimal) -> int:
    from rinaaz.inventory import half_up as h
    return h(x)


def new_order(owner, start=True) -> int:
    est = owner.post("/api/estimates", json={**EST, "customer_name": "Test Customer A"}).json()
    r = owner.post(f"/api/estimates/{est['id']}/confirm", json={}, headers={"Idempotency-Key": f"jc-{next(_n)}"})
    assert r.status_code == 201, r.text
    job = r.json()["order"]["id"]
    if start:
        assert owner.post(f"/api/jobs/{job}/start").status_code == 200
    return job


def issue(c, job, item, qty):
    r = post(c, f"/api/jobs/{job}/issue", {"item_id": item["id"], "qty": qty})
    assert r.status_code == 201, r.text
    return r.json()


def close(c, job, **body):
    return post(c, f"/api/jobs/{job}/closeout", body)


def material(c, job):
    return c.get(f"/api/jobs/{job}/material").json()


@pytest.fixture()
def stocked(api_owner, item, sup):
    buy(api_owner, sup, item, "JC-1", 10, 36000)                         # 10 sheets at Rs 3,600
    return item


# ---------------------------------------------------------------- issue and shortage
def test_issue_takes_stock_at_the_average_and_a_worker_may_issue(api_owner, api_asst, stocked):
    job = new_order(api_owner)
    r = issue(api_asst, job, stocked, 2)
    assert (r["covered"], r["shortage_qty"], r["warning"]) == (2, 0, None)
    st = stock(api_owner, stocked)
    assert (st["on_hand"], st["value_paise"]) == (8, 2880000)
    m = material(api_owner, job)
    assert m["issued"] == [{"item_id": stocked["id"], "item": stocked["label"], "qty": 2}] and m["issued_cost_paise"] == 720000


def test_a_shortage_is_recorded_without_cost_never_blocks_and_never_makes_stock_negative(api_owner, api_asst, stocked):
    job = new_order(api_owner)
    issue(api_owner, job, stocked, 8)                                     # 2 left
    r = issue(api_asst, job, stocked, 3)                                  # attempts 3, only 2 recorded
    assert (r["covered"], r["attempted"], r["shortage_qty"]) == (2, 3, 1) and "shortage" in r["warning"]
    assert stock(api_owner, stocked)["on_hand"] == 0                      # never negative, nothing invented
    m = material(api_owner, job)
    assert m["issued_cost_paise"] == 3600000 and m["open_shortage_qty"] == 1        # 10 sheets x 3,600: the shortage has no cost
    sh = m["shortages"][0]
    assert (sh["attempted_qty"], sh["covered_qty"], sh["shortage_qty"], sh["open_qty"]) == (3, 2, 1, 1)
    worker = material(api_asst, job)
    assert "issued_cost_paise" not in worker and "resolutions" not in worker["shortages"][0] and leaked_keys(worker) == set()


def test_with_no_stock_at_all_the_whole_issue_is_a_shortage(api_owner, item):
    job = new_order(api_owner)
    r = issue(api_owner, job, item, 4)
    assert (r["covered"], r["shortage_qty"]) == (0, 4)
    assert stock(api_owner, item)["on_hand"] == 0 and material(api_owner, job)["issued"] == []


def test_material_goes_only_to_pending_or_in_progress_orders(api_owner, stocked):
    job = new_order(api_owner)
    api_owner.post(f"/api/jobs/{job}/cancel", json={"reason": "no"})
    assert post(api_owner, f"/api/jobs/{job}/issue", {"item_id": stocked["id"], "qty": 1}).status_code == 422
    direct = api_owner.post("/api/jobs", json={"width_in": 12, "height_in": 48, "thickness_mm": 2, "pieces": 2, "weight_kg": 10,
                                               "price_per_kg": 145, "sheet_cost_per_kg": 70, "scrap_per_kg": 33, "density": 7.9,
                                               "customer_name": "Test Customer A"}).json()
    assert post(api_owner, f"/api/jobs/{direct['id']}/issue", {"item_id": stocked["id"], "qty": 1}).status_code == 422
    assert post(api_owner, "/api/jobs/9999/issue", {"item_id": stocked["id"], "qty": 1}).status_code == 404
    assert post(api_owner, "/api/jobs/1/issue", {"item_id": stocked["id"], "qty": 0}).status_code == 422


# ---------------------------------------------------------------- closeout and offcut valuation
def test_offcut_value_is_issued_cost_times_weight_share_and_the_job_is_charged_the_rest(api_owner, stocked):
    job = new_order(api_owner)
    issue(api_owner, job, stocked, 1)
    r = close(api_owner, job, finished_weight_kg=30, leftovers=[
        {"kind": "offcut", "source_item_id": stocked["id"], "length_in": 20, "width_in": 12, "weight_measured_kg": 6},
        {"kind": "scrap", "weight_kg": 1.5}])
    assert r.status_code == 201, r.text
    co = r.json()["closeout"]
    value = half_up(Decimal(360000) * 6 / W)
    assert co["issued_cost_paise"] == 360000 and co["offcut_value_paise"] == value and co["material_cost_paise"] == 360000 - value
    assert co["status"] == "final" and co["reasons"] == []
    assert float(co["issued_weight_kg"]) == pytest.approx(float(W))
    assert float(co["unaccounted_kg"]) == pytest.approx(float(W) - 30 - 6 - 1.5)
    off = r.json()["offcuts"][0]
    assert off["value_paise"] == value and off["valuation_status"] == "final" and off["weight_basis"] == "measured"
    items = {i["label"]: i for i in api_owner.get("/api/inventory/items").json()["items"]}
    piece = items["Test Mild Steel 2 mm 20 x 12 in offcut"]
    assert (piece["on_hand"], piece["value_paise"]) == (1, value)
    assert stock(api_owner, stocked)["on_hand"] == 9


def test_a_regular_offcut_without_a_weighing_uses_the_calculated_weight(api_owner, stocked):
    job = new_order(api_owner)
    issue(api_owner, job, stocked, 1)
    off = close(api_owner, job, finished_weight_kg=20, leftovers=[
        {"kind": "offcut", "source_item_id": stocked["id"], "length_in": 24, "width_in": 12}]).json()["offcuts"][0]
    calc_kg = calc.plate_weight_kg(Decimal(24), Decimal(12), Decimal(2), 1, Decimal("7.85"))
    assert off["weight_basis"] == "calculated" and float(off["weight_calc_kg"]) == pytest.approx(float(calc_kg))
    assert off["value_paise"] == half_up(Decimal(360000) * calc_kg / W) and off["provisional"] is False


def test_an_irregular_offcut_is_never_valued_from_its_rectangle_until_the_owner_weighs_it(api_owner, api_asst, stocked):
    job = new_order(api_owner)
    issue(api_owner, job, stocked, 1)
    r = close(api_asst, job, finished_weight_kg=25, leftovers=[
        {"kind": "offcut", "source_item_id": stocked["id"], "length_in": 30, "width_in": 20, "irregular": True}])
    assert r.status_code == 201, r.text                                   # a worker closes out; the operation is never blocked
    off = r.json()["offcuts"][0] if "offcuts" in r.json() else material(api_owner, job)["offcuts"][0]
    co = material(api_owner, job)["closeout"]
    assert off["value_paise"] == 0 and off["provisional"] and off["provisional_reason"] == "weight not established"
    assert co["status"] == "provisional" and "offcut weight not established" in co["reasons"] and co["material_cost_paise"] == 360000
    assert api_asst.post(f"/api/inventory/offcuts/{off['id']}/weigh", json={"weight_kg": 8, "reason": "x"}).status_code == 403
    assert api_owner.post(f"/api/inventory/offcuts/{off['id']}/weigh", json={"weight_kg": 8, "reason": " "}).status_code == 422
    ev = api_owner.post(f"/api/inventory/offcuts/{off['id']}/weigh", json={"weight_kg": 8, "reason": "weighed on the bench"})
    value = half_up(Decimal(360000) * 8 / W)
    assert ev.status_code == 201 and ev.json()["new_value_paise"] == value and ev.json()["delta_paise"] == value
    co = material(api_owner, job)["closeout"]
    assert co["status"] == "final" and co["material_cost_paise"] == 360000 - value
    piece = next(i for i in api_owner.get("/api/inventory/items").json()["items"] if i["kind"] == "offcut")
    assert piece["value_paise"] == value and piece["irregular"] is True            # item value = movements + valuation events
    assert api_owner.post(f"/api/inventory/offcuts/{off['id']}/weigh", json={"weight_kg": 9, "reason": "again"}).status_code == 422


def irregular_job(owner, item, *others):
    """An order closed out with `others` and one odd-shaped piece that has no weight; returns (job, that piece)."""
    job = new_order(owner)
    issue(owner, job, item, 1)
    r = close(owner, job, finished_weight_kg=1, leftovers=[*others, {
        "kind": "offcut", "source_item_id": item["id"], "length_in": 30, "width_in": 20, "irregular": True}])
    assert r.status_code == 201, r.text
    return job, next(o for o in material(owner, job)["offcuts"] if o["provisional"])


def weigh(c, off, kg):
    return c.post(f"/api/inventory/offcuts/{off['id']}/weigh", json={"weight_kg": kg, "reason": "weighed on the bench"})


def test_the_offcuts_of_an_order_together_never_weigh_more_than_its_sheets(api_owner, stocked):
    job, off = irregular_job(api_owner, stocked, {
        "kind": "offcut", "source_item_id": stocked["id"], "length_in": 80, "width_in": 40})
    big = calc.plate_weight_kg(Decimal(80), Decimal(40), Decimal(2), 1, Decimal("7.85"))
    refused = weigh(api_owner, off, 20)
    assert refused.status_code == 422 and "together" in refused.json()["detail"]
    assert str(W - big)[:5] in refused.json()["detail"]                             # says the most it can weigh
    assert material(api_owner, job)["closeout"]["status"] == "provisional"          # nothing was recorded or frozen
    assert weigh(api_owner, off, str((W - big).quantize(Decimal("0.001"), "ROUND_DOWN"))).status_code == 201
    co = material(api_owner, job)["closeout"]
    assert co["status"] == "final" and 0 <= co["material_cost_paise"] < 100


def test_an_unweighed_offcut_cannot_be_used_or_removed_until_it_is_weighed(api_owner, api_asst, stocked):
    _, off = irregular_job(api_owner, stocked)
    item = {"id": off["item_id"]}
    other = new_order(api_owner)
    tries = [post(api_asst, f"/api/jobs/{other}/issue", {"item_id": item["id"], "qty": 1}),
             post(api_owner, f"/api/jobs/{other}/damage", {"item_id": item["id"], "qty": 1, "reason": "bent"}),
             post(api_owner, "/api/inventory/adjustments", {"item_id": item["id"], "kind": "minus", "qty": 1, "reason": "lost"}),
             post(api_owner, "/api/inventory/counts", {"lines": [{"item_id": item["id"], "counted_qty": 0, "reason": "gone"}]})]
    for r in tries:
        assert r.status_code == 422 and "weigh" in r.json()["detail"], r.text
    assert stock(api_owner, item)["on_hand"] == 1 and material(api_owner, other)["shortages"] == []
    assert weigh(api_owner, off, 8).status_code == 201
    value = half_up(Decimal(360000) * 8 / W)
    issue(api_owner, other, item, 1)
    assert material(api_owner, other)["issued_cost_paise"] == value                 # its cost goes to the order that uses it
    assert (stock(api_owner, item)["on_hand"], stock(api_owner, item)["value_paise"]) == (0, 0)


def test_weighing_a_piece_that_already_left_stock_adds_no_stock_value(api_owner, stocked):
    job, off = irregular_job(api_owner, stocked)
    gone = api_owner.post(f"/api/inventory/offcuts/{off['id']}/to-scrap", json={"weight_kg": 8, "reason": "too small"})
    assert gone.status_code < 300, gone.text
    r = weigh(api_owner, off, 8)
    assert r.status_code == 201 and r.json()["new_value_paise"] == 0
    s = stock(api_owner, {"id": off["item_id"]})
    assert (s["on_hand"], s["value_paise"]) == (0, 0)
    co = material(api_owner, job)["closeout"]
    assert co["status"] == "final" and co["material_cost_paise"] == 360000


def test_closeout_refuses_impossible_input_and_writes_nothing(api_owner, stocked):
    job = new_order(api_owner)
    issue(api_owner, job, stocked, 1)
    heavy = close(api_owner, job, finished_weight_kg=10, leftovers=[
        {"kind": "offcut", "source_item_id": stocked["id"], "length_in": 20, "width_in": 12, "weight_measured_kg": 999}])
    assert heavy.status_code == 422 and "more than the material issued" in heavy.json()["detail"]
    assert material(api_owner, job)["closeout"] is None
    assert api_owner.get("/api/inventory/items", params={"q": "offcut"}).json()["items"] == []
    for body in ({"leftovers": []}, {"finished_weight_kg": 5, "leftovers": [{"kind": "scrap"}]},
                 {"finished_weight_kg": 5, "leftovers": [{"kind": "offcut", "length_in": 1, "width_in": 1}]},
                 {"finished_weight_kg": 5, "leftovers": [{"kind": "offcut", "source_item_id": 9999, "length_in": 1, "width_in": 1}]}):
        assert close(api_owner, job, **body).status_code == 422, body
    assert close(api_owner, job, finished_weight_kg=30, leftovers=[]).status_code == 201
    assert close(api_owner, job, finished_weight_kg=30, leftovers=[]).status_code == 409
    assert post(api_owner, f"/api/jobs/{job}/issue", {"item_id": stocked["id"], "qty": 1}).status_code == 422     # closed out


def test_weights_that_do_not_add_up_flag_the_closeout_for_review(api_owner, stocked):
    job = new_order(api_owner)
    issue(api_owner, job, stocked, 1)
    co = close(api_owner, job, finished_weight_kg=float(W) * 1.05, leftovers=[]).json()["closeout"]
    assert co["needs_review"] is True and co["status"] == "provisional" and any("2 %" in r for r in co["reasons"])


def test_a_cancelled_order_can_close_out_its_loss_without_a_finished_weight(api_owner, stocked):
    job = new_order(api_owner)
    issue(api_owner, job, stocked, 1)
    api_owner.post(f"/api/jobs/{job}/cancel", json={"reason": "customer withdrew"})
    co = close(api_owner, job, leftovers=[]).json()["closeout"]
    assert co["material_cost_paise"] == 360000 and float(co["finished_weight_kg"]) == 0 and co["status"] == "final"


def test_issuing_from_stock_whose_cost_is_unknown_keeps_the_job_provisional(api_owner, mat, item):
    sess = api_owner.post("/api/inventory/opening", json={"count_date": "2026-11-01"}).json()
    api_owner.put(f"/api/inventory/opening/{sess['id']}/lines", json={"lines": [{"item_id": item["id"], "qty": 2}]})
    api_owner.post(f"/api/inventory/opening/{sess['id']}/finalize")
    job = new_order(api_owner)
    issue(api_owner, job, item, 1)
    co = close(api_owner, job, finished_weight_kg=30, leftovers=[]).json()["closeout"]
    assert co["status"] == "provisional" and "cost is not set" in co["reasons"][0] and co["issued_cost_paise"] == 0


# ---------------------------------------------------------------- shortage resolution (owner)
def short_job(owner, item):
    """An order with one covered sheet and one shortage (stock had exactly 1 sheet)."""
    job = new_order(owner)
    issue(owner, job, item, 2)
    return job, material(owner, job)["shortages"][0]


@pytest.fixture()
def one_sheet(api_owner, item, sup):
    buy(api_owner, sup, item, "SH-1", 1, 3600)
    return item


def resolve(c, shortage, **body):
    return post(c, f"/api/inventory/shortages/{shortage['id']}/resolve", body)


def test_owner_valuation_prices_the_shortage_without_moving_stock_and_finalizes_the_job(api_owner, api_asst, one_sheet):
    job, sh = short_job(api_owner, one_sheet)
    close(api_owner, job, finished_weight_kg=30, leftovers=[])
    assert material(api_owner, job)["closeout"]["status"] == "provisional"
    before = stock(api_owner, one_sheet)
    assert resolve(api_asst, sh, action="no_cost_material", qty=1, reason="x").status_code == 403
    for bad in ({"action": "owner_valuation", "qty": 1, "reason": "quote"},
                {"action": "owner_valuation", "qty": 1, "reason": "quote", "unit_cost_rupees": 3500},
                {"action": "owner_valuation", "qty": 2, "reason": "quote", "unit_cost_rupees": 3500, "valuation_basis": "quote"},
                {"action": "owner_valuation", "qty": 1, "reason": " ", "unit_cost_rupees": 3500, "valuation_basis": "quote"}):
        assert resolve(api_owner, sh, **bad).status_code == 422, bad
    r = resolve(api_owner, sh, action="owner_valuation", qty=1, reason="bought before records", unit_cost_rupees=3500,
                valuation_basis="supplier quote of 3 Nov")
    assert r.status_code == 201 and r.json()["open_qty"] == 0
    after = stock(api_owner, one_sheet)
    assert (after["on_hand"], after["value_paise"]) == (before["on_hand"], before["value_paise"])      # stock and value unchanged
    m = material(api_owner, job)
    assert m["issued_cost_paise"] == 360000 + 350000 and m["closeout"]["status"] == "final" and m["open_shortage_qty"] == 0
    assert m["shortages"][0]["resolutions"][0]["action"] == "owner_valuation"


def test_a_resolution_is_reversed_by_a_new_row_while_the_job_is_provisional(api_owner, one_sheet):
    job, sh = short_job(api_owner, one_sheet)
    close(api_owner, job, finished_weight_kg=30, leftovers=[                      # an unweighed irregular offcut keeps it provisional
        {"kind": "offcut", "source_item_id": one_sheet["id"], "length_in": 30, "width_in": 20, "irregular": True}])
    first = resolve(api_owner, sh, action="owner_valuation", qty=1, reason="quote", unit_cost_rupees=3500, valuation_basis="quote").json()
    rid = first["resolutions"][0]["id"]
    assert material(api_owner, job)["issued_cost_paise"] == 360000 + 350000
    before = stock(api_owner, one_sheet)
    rev = resolve(api_owner, sh, action="reversal", reason="valued in error", reverses_resolution_id=rid)
    assert rev.status_code == 201 and rev.json()["open_qty"] == 1
    assert resolve(api_owner, sh, action="reversal", reason="again", reverses_resolution_id=rid).status_code == 422
    m = material(api_owner, job)
    assert m["issued_cost_paise"] == 360000 and m["open_shortage_qty"] == 1 and len(m["shortages"][0]["resolutions"]) == 2
    assert "open stock shortage" in m["closeout"]["reasons"]
    after = stock(api_owner, one_sheet)
    assert (after["on_hand"], after["value_paise"]) == (before["on_hand"], before["value_paise"])      # the pair nets to nothing


def test_a_final_cost_is_never_restated_by_a_reversal(api_owner, one_sheet):
    job, sh = short_job(api_owner, one_sheet)
    close(api_owner, job, finished_weight_kg=30, leftovers=[])
    rid = resolve(api_owner, sh, action="owner_valuation", qty=1, reason="quote", unit_cost_rupees=3500,
                  valuation_basis="quote").json()["resolutions"][0]["id"]
    assert material(api_owner, job)["closeout"]["status"] == "final"
    refused = resolve(api_owner, sh, action="reversal", reason="oops", reverses_resolution_id=rid)
    assert refused.status_code == 422 and "never restated" in refused.json()["detail"]


def test_stock_found_issues_at_the_average_after_the_stock_is_recorded(api_owner, one_sheet, sup):
    job, sh = short_job(api_owner, one_sheet)
    assert resolve(api_owner, sh, action="stock_found", qty=1, reason="found").status_code == 422        # nothing recorded yet
    buy(api_owner, sup, one_sheet, "SH-2", 1, 4000)
    assert resolve(api_owner, sh, action="stock_found", qty=1, reason="late purchase recorded").status_code == 201
    assert material(api_owner, job)["issued_cost_paise"] == 360000 + 400000
    assert stock(api_owner, one_sheet)["on_hand"] == 0


def test_no_cost_material_and_entry_error_add_nothing_to_the_cost(api_owner, one_sheet):
    job, sh = short_job(api_owner, one_sheet)
    assert resolve(api_owner, sh, action="no_cost_material", qty=2, reason="customer supplied").status_code == 422     # only 1 open
    assert resolve(api_owner, sh, action="entry_error", qty=1, reason="never issued").json()["open_qty"] == 0
    assert material(api_owner, job)["issued_cost_paise"] == 360000


def test_resolutions_and_shortages_cannot_be_rewritten(api_owner, api_app, one_sheet):
    job, sh = short_job(api_owner, one_sheet)
    resolve(api_owner, sh, action="no_cost_material", qty=1, reason="customer supplied")
    con = sqlite3.connect(str(api_app.state.engine.url.database))
    for table in ("stock_shortages", "stock_shortage_resolutions"):
        with pytest.raises(sqlite3.DatabaseError, match="append-only"):
            con.execute(f"UPDATE {table} SET id=id")
        with pytest.raises(sqlite3.DatabaseError, match="append-only"):
            con.execute(f"DELETE FROM {table}")
    con.close()


# ---------------------------------------------------------------- damage
def test_job_damage_is_a_direct_cost_counted_once_and_not_material_cost(api_owner, stocked):
    job = new_order(api_owner)
    issue(api_owner, job, stocked, 1)
    r = post(api_owner, f"/api/jobs/{job}/damage", {"item_id": stocked["id"], "qty": 1, "reason": "dropped on the floor"})
    assert r.status_code == 201 and r.json()["qty"] == 1
    m = material(api_owner, job)
    assert m["damage_paise"] == 360000 and m["issued_cost_paise"] == 360000
    assert stock(api_owner, stocked)["on_hand"] == 8
    assert post(api_owner, f"/api/jobs/{job}/damage", {"item_id": stocked["id"], "qty": 1, "reason": " "}).status_code == 422


# ---------------------------------------------------------------- reclassification (owner)
def test_an_offcut_reclassified_as_scrap_leaves_stock_at_its_value_and_never_silently(api_owner, api_asst, stocked):
    job = new_order(api_owner)
    issue(api_owner, job, stocked, 1)
    off = close(api_owner, job, finished_weight_kg=30, leftovers=[
        {"kind": "offcut", "source_item_id": stocked["id"], "length_in": 20, "width_in": 12, "weight_measured_kg": 6}]).json()["offcuts"][0]
    url = f"/api/inventory/offcuts/{off['id']}/to-scrap"
    assert api_asst.post(url, json={"reason": "too small"}).status_code == 403
    assert api_owner.post(url, json={"reason": " "}).status_code == 422
    assert api_owner.post(url, json={"reason": "too small to use"}).status_code == 201
    piece = next(i for i in api_owner.get("/api/inventory/items", params={"include_inactive": True}).json()["items"] if i["kind"] == "offcut")
    assert (piece["on_hand"], piece["value_paise"]) == (0, 0)
    assert api_owner.post(url, json={"reason": "again"}).status_code == 422
    moves = [m["type"] for m in api_owner.get("/api/inventory/movements", params={"type": "reclass_out"}).json()["items"]]
    assert moves == ["reclass_out"]
    assert material(api_owner, job)["closeout"]["material_cost_paise"] == 360000 - off["value_paise"]      # the job is not restated


def test_scrap_can_return_to_stock_only_while_unsold(api_owner, stocked):
    job = new_order(api_owner)
    issue(api_owner, job, stocked, 1)
    close(api_owner, job, finished_weight_kg=30, leftovers=[{"kind": "scrap", "weight_kg": 8}])
    body = {"source_item_id": stocked["id"], "length_in": 10, "width_in": 10, "weight_measured_kg": 3, "reason": "usable after all"}
    api_owner.post("/api/scrap-sales", json={"sold_on": "2026-11-05", "weight_kg": 6, "amount_rupees": 100})
    refused = api_owner.post(f"/api/jobs/{job}/scrap-to-offcut", json=body)
    assert refused.status_code == 422 and "sold scrap" in refused.json()["detail"]                      # only 2 kg are left
    api_owner.post("/api/scrap-sales", json={"sold_on": "2026-11-05", "weight_kg": 0.5, "amount_rupees": 1})
    ok = api_owner.post(f"/api/jobs/{job}/scrap-to-offcut", json={**body, "weight_measured_kg": 1.5})
    assert ok.status_code == 201 and ok.json()["value_paise"] == half_up(Decimal(360000) * Decimal("1.5") / W)


# ---------------------------------------------------------------- triggers and review
def test_a_final_closeout_is_frozen_and_offcut_records_are_append_only(api_owner, api_app, stocked, mat):
    job = new_order(api_owner)
    issue(api_owner, job, stocked, 1)
    close(api_owner, job, finished_weight_kg=30, leftovers=[
        {"kind": "offcut", "source_item_id": stocked["id"], "length_in": 20, "width_in": 12, "weight_measured_kg": 6},
        {"kind": "scrap", "weight_kg": 1}])
    con = sqlite3.connect(str(api_app.state.engine.url.database))
    with pytest.raises(sqlite3.DatabaseError, match="final closeout cannot be changed"):
        con.execute("UPDATE job_material_closeouts SET material_cost_paise=1")
    with pytest.raises(sqlite3.DatabaseError, match="cannot be deleted"):
        con.execute("DELETE FROM job_material_closeouts")
    for table in ("offcut_records", "leftover_classifications", "scrap_movements"):
        with pytest.raises(sqlite3.DatabaseError, match="append-only"):
            con.execute(f"UPDATE {table} SET id=id")
    other = con.execute("INSERT INTO inventory_items (material_id, thickness_mm, length_in, width_in, kind, label, irregular, active, created_at) "
                        "VALUES (?, '5', '10', '10', 'offcut', 'x', 0, 1, '2026-11-01 00:00:00')", (mat["id"],)).lastrowid
    with pytest.raises(sqlite3.DatabaseError, match="material and thickness"):
        con.execute("INSERT INTO offcut_records (item_id, offcut_movement_id, origin_job_id, origin_item_id, length_in, width_in, irregular, "
                    "density_used, weight_basis, issued_cost_paise, issued_weight_kg, allocation_basis, allocated_cost_paise, valuation_status, "
                    "recorded_by, recorded_at) VALUES (?, 1, ?, ?, '1', '1', 0, '7.85', 'calculated', 1, '1', 'weight_share', 0, 'final', 1, "
                    "'2026-11-01 00:00:00')", (other, job, stocked["id"]))
    con.close()


def test_the_review_screen_counts_what_needs_the_owner(api_owner, api_asst, one_sheet):
    job, sh = short_job(api_owner, one_sheet)
    close(api_owner, job, finished_weight_kg=30, leftovers=[
        {"kind": "offcut", "source_item_id": one_sheet["id"], "length_in": 30, "width_in": 20, "irregular": True}])
    r = api_owner.get("/api/inventory/needs-review").json()
    assert (r["open_shortages"], r["provisional_offcuts"], r["total"]) == (1, 1, 2)
    assert api_asst.get("/api/inventory/needs-review").status_code == 403
    assert [x["order_no"] for x in api_owner.get("/api/inventory/shortages").json()["items"]] != []
    assert len(api_owner.get("/api/inventory/offcuts", params={"provisional_only": True}).json()["items"]) == 1


def test_stock_value_reconciles_to_the_ledger_after_a_busy_scenario(api_owner, stocked):
    """purchases 36,000 - issues + offcut returned (+ valuation) = the stock value the item list reports."""
    job = new_order(api_owner)
    issue(api_owner, job, stocked, 4)
    close(api_owner, job, finished_weight_kg=100, leftovers=[
        {"kind": "offcut", "source_item_id": stocked["id"], "length_in": 40, "width_in": 24, "weight_measured_kg": 10},
        {"kind": "offcut", "source_item_id": stocked["id"], "length_in": 30, "width_in": 20, "irregular": True}])
    off = material(api_owner, job)["offcuts"]
    irregular = next(o for o in off if o["irregular"])
    api_owner.post(f"/api/inventory/offcuts/{irregular['id']}/weigh", json={"weight_kg": 5, "reason": "weighed"})
    listing = api_owner.get("/api/inventory/items").json()
    total = listing["total_value_paise"]
    movements = api_owner.get("/api/inventory/movements", params={"limit": 200}).json()["items"]
    ledger = sum(m["total_cost_paise"] or 0 for m in movements)
    events = half_up(Decimal(4 * 360000) * 5 / (4 * W))
    assert total == ledger + events
    assert total == 3600000 - 4 * 360000 + sum(o["value_paise"] for o in material(api_owner, job)["offcuts"])


def test_scrap_from_a_closeout_counts_in_scrap_on_hand_until_sold(api_owner, stocked):
    q = {"start": "2026-11-01", "end": "2026-12-01"}
    before = float(api_owner.get("/api/reports/summary", params=q).json()["scrap_on_hand_kg"])
    job = new_order(api_owner)
    issue(api_owner, job, stocked, 1)
    close(api_owner, job, finished_weight_kg=30, leftovers=[{"kind": "scrap", "weight_kg": 2.5}])
    assert float(api_owner.get("/api/reports/summary", params=q).json()["scrap_on_hand_kg"]) == pytest.approx(before + 2.5)
    api_owner.post("/api/scrap-sales", json={"sold_on": "2026-11-05", "weight_kg": 1, "amount_rupees": 30})
    assert float(api_owner.get("/api/reports/summary", params=q).json()["scrap_on_hand_kg"]) == pytest.approx(before + 1.5)
