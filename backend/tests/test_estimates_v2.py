"""Estimates API v2 (Plan 2A task 7): defaults, assistant masking, list/search/paging, order draft."""
import json
from pathlib import Path

import pytest

from rinaaz import calc

V = json.loads((Path(__file__).parent / "golden_vectors.json").read_text())["estimator_sheet1"]
# the golden vector keeps the Excel names (Side A / Side B); the API says height / width (D-23). Weights are symmetric.
FULL = {{"side_a_in": "height_in", "side_b_in": "width_in"}.get(k, k): v for k, v in V["inputs"].items()}   # owner body: density 8.2, rates 86 / 33
PLAIN = {k: v for k, v in FULL.items() if k not in ("density", "sheet_cost_per_kg", "scrap_per_kg")}
FORBIDDEN = {"profit", "margin", "sheet_cost", "sheet_cost_per_kg", "scrap_per_kg", "scrap_value", "est_scrap_value",
             "material_cost", "margin_incl_est_scrap", "margin_incl_scrap", "excel_profit", "rates_source", "density"}
WEIGHTS = {"total_weight_kg", "usable_weight_kg", "loss_weight_kg", "sell_value"}
OWNER_RESULTS = {"material_cost", "margin", "est_scrap_value", "margin_incl_est_scrap"}
SHEETS = {"pieces", "weight_per_sheet_kg"}   # live calculation only: not stored on a saved estimate
JOB = dict(width_in=9, height_in=88, thickness_mm=3, pieces=2, weight_kg=17, price_per_kg=200,
           customer_name="Test Customer A", order_date="2026-10-21")


def leaks(node) -> set:
    if isinstance(node, dict):
        return (FORBIDDEN & node.keys()) | set().union(*(leaks(v) for v in node.values()), set())
    if isinstance(node, list):
        return set().union(*(leaks(v) for v in node), set())
    return set()


def close(actual, expected):
    assert abs(float(actual) - expected) < 1e-9, (actual, expected)


def set_defaults(owner, sheet=86, scrap=33, density=None):
    body = {"default_sheet_cost_per_kg": sheet, "default_scrap_per_kg": scrap} | ({"density": density} if density else {})
    assert owner.put("/api/settings", json=body).status_code == 200


# ---------------- golden / owner ----------------
def test_owner_calc_and_saved_estimate_match_golden_vector(api_owner):
    calc_out = api_owner.post("/api/calc/estimate", json=FULL).json()
    made = api_owner.post("/api/estimates", json={**FULL, "customer_name": "Test Customer A", "note": "gate"})
    assert made.status_code == 201
    saved = made.json()
    got = api_owner.get(f"/api/estimates/{saved['id']}").json()
    expected = {("est_scrap_value" if k == "scrap_value" else "margin_incl_est_scrap" if k == "margin_incl_scrap" else k): v
                for k, v in V["expected"].items()}
    assert set(calc_out) == WEIGHTS | OWNER_RESULTS | SHEETS
    assert not SHEETS & saved["results"].keys()
    for k, v in expected.items():
        close(calc_out[k], v)
        close(saved["results"][k], v)
        close(got["results"][k], v)
    assert "scrap_value" not in calc_out and "margin_incl_scrap" not in calc_out
    assert got.keys() == {"id", "customer_id", "customer", "created_at", "inputs", "results", "note", "converted_order_no"}
    assert (got["customer"], got["note"], got["converted_order_no"]) == ("Test Customer A", "gate", None)
    assert {"sheet_cost_per_kg", "scrap_per_kg", "density"} <= got["inputs"].keys()


# ---------------- weight per sheet ----------------
@pytest.mark.parametrize("pieces, height, width, thickness, per_sheet", [
    (2, 48, 24, 2, 12.188878848),          # the owner's example: 24.378 kg in all
    (1, 48, 24, 2, 12.188878848),
    (7, 9, 88, 3, 12.569781312),
])
def test_calc_gives_one_sheet_and_the_total_that_matches_it(api_owner, api_asst, pieces, height, width, thickness, per_sheet):
    set_defaults(api_owner, density=8.2)
    body = {**PLAIN, "pieces": pieces, "height_in": height, "width_in": width, "thickness_mm": thickness}
    for client in (api_owner, api_asst):
        out = client.post("/api/calc/estimate", json=body).json()
        assert out["pieces"] == pieces
        close(out["weight_per_sheet_kg"], per_sheet)
        close(out["total_weight_kg"], per_sheet * pieces)


# ---------------- defaults ----------------
def test_owner_omitted_rates_and_density_use_defaults(api_owner):
    set_defaults(api_owner, density=8.2)
    body = {k: v for k, v in FULL.items() if k not in ("density", "sheet_cost_per_kg", "scrap_per_kg")}
    out = api_owner.post("/api/calc/estimate", json=body).json()
    for k, v in V["expected"].items():
        close(out["est_scrap_value" if k == "scrap_value" else "margin_incl_est_scrap" if k == "margin_incl_scrap" else k], v)
    stored = api_owner.post("/api/estimates", json=body).json()["inputs"]
    assert (float(stored["sheet_cost_per_kg"]), float(stored["scrap_per_kg"]), float(stored["density"])) == (86, 33, 8.2)


def test_assistant_uses_defaults_and_sees_only_weights_and_sell_value(api_owner, api_asst):
    set_defaults(api_owner, density=8.2)
    out = api_asst.post("/api/calc/estimate", json=PLAIN).json()
    assert set(out) == WEIGHTS | SHEETS
    for k in WEIGHTS:
        close(out[k], V["expected"][k])
    made = api_asst.post("/api/estimates", json=PLAIN).json()
    assert set(made["results"]) == WEIGHTS
    close(made["results"]["sell_value"], V["expected"]["sell_value"])
    # the owner reads the same estimate with the default rates that were applied
    got = api_owner.get(f"/api/estimates/{made['id']}").json()
    close(got["results"]["material_cost"], V["expected"]["material_cost"])
    close(got["results"]["margin_incl_est_scrap"], V["expected"]["margin_incl_scrap"])


def test_density_omitted_means_material_density(api_owner):
    set_defaults(api_owner)
    body = {k: v for k, v in FULL.items() if k != "density"}
    out = api_owner.post("/api/calc/estimate", json=body).json()
    expect = calc.plate_weight_kg(9, 88, 3, 2, api_owner.get("/api/reference").json()["density"])
    close(out["total_weight_kg"], float(expect))


@pytest.mark.parametrize("path", ["/api/calc/estimate", "/api/estimates"])
def test_missing_defaults_is_422_for_both_roles(api_owner, api_asst, path):
    for client in (api_asst, api_owner):
        r = client.post(path, json=PLAIN)
        assert r.status_code == 422 and "default rates have not been set by the owner" in r.json()["detail"]
    assert api_owner.get("/api/estimates").json()["total"] == 0


@pytest.mark.parametrize("path", ["/api/calc/estimate", "/api/estimates"])
@pytest.mark.parametrize("one", [{"sheet_cost_per_kg": 86}, {"scrap_per_kg": 33}])
def test_supplying_only_one_rate_is_422(api_owner, path, one):
    set_defaults(api_owner)
    assert api_owner.post(path, json={**PLAIN, **one}).status_code == 422


@pytest.mark.parametrize("path", ["/api/calc/estimate", "/api/estimates"])
@pytest.mark.parametrize("field", ["density", "sheet_cost_per_kg", "scrap_per_kg"])
def test_assistant_owner_only_inputs_are_403(api_owner, api_asst, path, field):
    set_defaults(api_owner)
    r = api_asst.post(path, json={**PLAIN, field: FULL[field]})
    assert r.status_code == 403 and r.json() == {"detail": "owner only"}
    assert api_asst.post(path, json={**PLAIN, field: None}).status_code in (200, 201)


# ---------------- masking on every read ----------------
def test_assistant_reads_are_masked_everywhere(api_owner, api_asst):
    set_defaults(api_owner)
    eid = api_owner.post("/api/estimates", json={**FULL, "customer_name": "Test Customer A", "note": "n"}).json()["id"]
    reads = [api_asst.get(f"/api/estimates/{eid}"), api_asst.get("/api/estimates"),
             api_asst.get(f"/api/estimates/{eid}/order-draft"), api_asst.post("/api/estimates", json=PLAIN),
             api_asst.post("/api/calc/estimate", json=PLAIN)]
    for r in reads:
        assert r.status_code < 300, r.text
        assert leaks(r.json()) == set(), (str(r.request.url), leaks(r.json()))
    one = reads[0].json()
    assert set(one["results"]) == WEIGHTS
    assert not {"sheet_cost_per_kg", "scrap_per_kg", "density"} & one["inputs"].keys()
    assert {"pieces", "height_in", "width_in", "thickness_mm", "sell_per_kg", "loss_share"} <= one["inputs"].keys()
    assert reads[1].json()["items"][0]["results"].keys() == WEIGHTS


# ---------------- list / search / paging ----------------
def make(owner, name=None, note=None, **over):
    body = {**FULL, **over} | ({"customer_name": name} if name else {}) | ({"note": note} if note else {})
    r = owner.post("/api/estimates", json=body)
    assert r.status_code == 201, r.text
    return r.json()["id"]


def test_list_newest_first_search_and_paging(api_owner):
    a = make(api_owner, "Test Customer Alpha", "gate panel")
    b = make(api_owner, "Test Customer Beta", None)
    c = make(api_owner, None, "Alpha-grade check")
    d = make(api_owner, "Test Customer Alpha", "window")
    ids = lambda r: [e["id"] for e in r.json()["items"]]  # noqa: E731
    everything = api_owner.get("/api/estimates")
    assert ids(everything) == [d, c, b, a] and everything.json()["total"] == 4
    by_name = api_owner.get("/api/estimates", params={"q": "alpha"})          # name OR note, any case
    assert ids(by_name) == [d, c, a] and by_name.json()["total"] == 3
    assert ids(api_owner.get("/api/estimates", params={"q": "GATE"})) == [a]
    assert api_owner.get("/api/estimates", params={"q": "zzz"}).json() == {"items": [], "total": 0}
    page = api_owner.get("/api/estimates", params={"limit": 2, "offset": 1})
    assert ids(page) == [c, b] and page.json()["total"] == 4
    assert ids(api_owner.get("/api/estimates", params={"limit": 2, "offset": 3})) == [a]
    for bad in ({"limit": 0}, {"limit": 1001}, {"offset": -1}):
        assert api_owner.get("/api/estimates", params=bad).status_code == 422
    item = everything.json()["items"][0]
    assert item.keys() == {"id", "customer_id", "customer", "created_at", "inputs", "results", "note", "converted_order_no"}
    assert item["note"] == "window" and OWNER_RESULTS <= item["results"].keys()
    no_customer = everything.json()["items"][1]
    assert (no_customer["customer_id"], no_customer["customer"]) == (None, None)


def test_percent_in_search_is_literal(api_owner):
    make(api_owner, "Test Customer A", "50% advance")
    make(api_owner, "Test Customer B", "other")
    assert api_owner.get("/api/estimates", params={"q": "%"}).json()["total"] == 1


# ---------------- converted flag ----------------
def test_converted_order_no_is_lowest_live_order(api_owner):
    set_defaults(api_owner)
    eid, other = make(api_owner, "Test Customer A"), make(api_owner, "Test Customer B")
    api_owner.post("/api/jobs", json=JOB)                                            # order 1, unrelated
    first = api_owner.post("/api/jobs", json={**JOB, "estimate_id": eid}).json()      # order 2
    # one live order per estimate (spec C.3): a second order from it is refused
    dup = api_owner.post("/api/jobs", json={**JOB, "estimate_id": eid})
    assert dup.status_code == 409 and "already order #2" in dup.json()["detail"]
    flag = lambda i: api_owner.get(f"/api/estimates/{i}").json()["converted_order_no"]  # noqa: E731
    assert flag(eid) == 2 and flag(other) is None
    by_id = {e["id"]: e["converted_order_no"] for e in api_owner.get("/api/estimates").json()["items"]}
    assert by_id == {eid: 2, other: None}
    # deleting the order frees the estimate: a new order takes the flag
    assert api_owner.post(f"/api/jobs/{first['id']}/delete", json={"reason": "dup"}).status_code == 200
    assert flag(eid) is None
    second = api_owner.post("/api/jobs", json={**JOB, "estimate_id": eid}).json()     # order 3
    assert second["order_no"] == 3 and flag(eid) == 3
    assert api_owner.post(f"/api/jobs/{second['id']}/delete", json={"reason": "dup"}).status_code == 200
    assert flag(eid) is None


def test_assistant_sees_converted_flag(api_owner, api_asst):
    set_defaults(api_owner)
    eid = make(api_owner, "Test Customer A")
    assert api_asst.post("/api/jobs", json={k: v for k, v in JOB.items()} | {"estimate_id": eid}).status_code == 201
    assert api_asst.get(f"/api/estimates/{eid}").json()["converted_order_no"] == 1


# ---------------- order draft ----------------
def test_order_draft_contents_identical_for_both_roles(api_owner, api_asst):
    eid = make(api_owner, "Test Customer A", "note")
    owner_draft = api_owner.get(f"/api/estimates/{eid}/order-draft")
    assert owner_draft.status_code == 200
    d = owner_draft.json()
    assert d.keys() == {"customer_name", "width_in", "height_in", "thickness_mm", "pieces", "price_per_kg",
                        "estimate_id", "forecast_weight_kg", "legacy_sizes"}
    assert (d["customer_name"], d["width_in"], d["height_in"], d["thickness_mm"], d["pieces"], d["price_per_kg"],
            d["estimate_id"], d["legacy_sizes"]) == ("Test Customer A", 88, 9, 3, 2, 200, eid, False)
    close(d["forecast_weight_kg"], V["expected"]["usable_weight_kg"])
    assert api_asst.get(f"/api/estimates/{eid}/order-draft").json() == d


def test_order_draft_without_customer(api_owner):
    d = api_owner.get(f"/api/estimates/{make(api_owner)}/order-draft").json()
    assert d["customer_name"] is None


def test_unknown_estimate_is_404(api_owner, api_asst):
    for client in (api_owner, api_asst):
        assert client.get("/api/estimates/999").status_code == 404
        assert client.get("/api/estimates/999/order-draft").status_code == 404


# ---------------- Height / Width (D-23) ----------------
def test_height_and_width_reach_the_order_exactly_and_the_weight_does_not_depend_on_which_is_which(api_owner):
    body = {**FULL, "height_in": 72, "width_in": 48}
    swapped = api_owner.post("/api/calc/estimate", json={**FULL, "height_in": 48, "width_in": 72}).json()
    assert api_owner.post("/api/calc/estimate", json=body).json() == swapped            # symmetric: same money either way
    eid = api_owner.post("/api/estimates", json=body).json()["id"]
    stored = api_owner.get(f"/api/estimates/{eid}").json()["inputs"]
    assert (stored["height_in"], stored["width_in"], stored["dim_v"]) == ("72", "48", "2") and "side_a_in" not in stored
    d = api_owner.get(f"/api/estimates/{eid}/order-draft").json()
    assert (d["height_in"], d["width_in"], d["legacy_sizes"]) == (72, 48, False)       # converted order shows what the estimate showed
    made = api_owner.post("/api/jobs", json={**JOB, "height_in": d["height_in"], "width_in": d["width_in"],
                                             "estimate_id": eid, "sheet_cost_per_kg": 86, "scrap_per_kg": 33})
    assert made.status_code == 201, made.text
    assert (made.json()["height_in"], made.json()["width_in"]) == (72, 48)


def test_the_old_side_a_side_b_names_are_refused(api_owner):
    old = {k: v for k, v in FULL.items() if k not in ("height_in", "width_in")} | {"side_a_in": 9, "side_b_in": 88}
    assert api_owner.post("/api/calc/estimate", json=old).status_code == 422


def test_an_estimate_saved_before_the_change_keeps_its_old_mapping_and_is_flagged(api_owner):
    from sqlalchemy import text
    eid = api_owner.post("/api/estimates", json={**FULL, "height_in": 1, "width_in": 1}).json()["id"]
    legacy = {k: v for k, v in api_owner.get(f"/api/estimates/{eid}").json()["inputs"].items()
              if k not in ("height_in", "width_in", "dim_v")} | {"side_a_in": "48", "side_b_in": "72"}
    with api_owner.app.state.engine.begin() as c:                     # what a schema-3 era estimate looks like
        c.execute(text("UPDATE estimates SET inputs = :i WHERE id = :id"), {"i": json.dumps(legacy), "id": eid})
    shown = api_owner.get(f"/api/estimates/{eid}").json()["inputs"]
    assert shown["side_a_in"] == "48" and "height_in" not in shown      # never rewritten
    d = api_owner.get(f"/api/estimates/{eid}/order-draft").json()
    assert (d["width_in"], d["height_in"], d["legacy_sizes"]) == (48, 72, True)         # A was the order width, as it always was
