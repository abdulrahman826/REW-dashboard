"""Orders API v2 (Plan 2A task 6): default rates, search/paging, history, prefill, extra-cutting edit."""
from datetime import date, timedelta

import pytest
from sqlalchemy import event

from rinaaz import services as svc
from rinaaz.models import User

BASE = dict(width_in=12, height_in=48, thickness_mm=2, pieces=2, weight_kg=10, price_per_kg=145)
RATES = dict(sheet_cost_per_kg=70, scrap_per_kg=33)
OWNER_JOB = {**BASE, **RATES, "customer_name": "Test Customer A", "order_date": "2026-10-21"}
ASST_JOB = {**BASE, "customer_name": "Test Customer A", "order_date": "2026-10-21"}
FORBIDDEN = {"profit", "margin", "sheet_cost", "sheet_cost_per_kg", "scrap_per_kg", "scrap_value", "material_cost",
             "margin_incl_scrap", "rates_source", "excel_profit", "est_scrap_value"}
OWNER_KEYS = {"sheet_cost_per_kg", "scrap_per_kg", "sheet_cost", "margin", "est_scrap_value", "excel_profit",
              "rates_source"}
EVERYONE_KEYS = {"paid_paise", "due_paise", "estimate_id", "created_at"}


def leaks(node) -> set:
    if isinstance(node, dict):
        return (FORBIDDEN & node.keys()) | set().union(*(leaks(v) for v in node.values()), set())
    if isinstance(node, list):
        return set().union(*(leaks(v) for v in node), set())
    return set()


def bare(job: dict) -> dict:
    """A detail response minus the extra `payments` list, comparable with a create/patch/list response."""
    return {k: v for k, v in job.items() if k != "payments"}


def set_defaults(owner, sheet=70, scrap=33):
    r = owner.put("/api/settings", json={"default_sheet_cost_per_kg": sheet, "default_scrap_per_kg": scrap})
    assert r.status_code == 200, r.text


def seed(app, n):
    """n cut orders straight through the service: 7 customers, 10 distinct dates (lots of ties), 5 amounts."""
    with app.state.session_factory() as s:
        owner = s.query(User).filter_by(username="owner").one()
        for i in range(n):
            svc.create_job(s, owner, customer_name=f"Test Customer {chr(65 + i % 7)}",
                           order_date=date(2026, 10, 1) + timedelta(days=i % 10), width_in=12, height_in=48,
                           thickness_mm=2, pieces=2, weight_kg=10 + i % 5, price_per_kg=145, **RATES)
        s.commit()


def ids(r):
    assert r.status_code == 200, r.text
    return [j["id"] for j in r.json()["items"]]


# ---------------- default rates ----------------
def test_assistant_order_uses_default_rates_and_is_flagged(api_owner, api_asst):
    set_defaults(api_owner)
    made = api_asst.post("/api/jobs", json=ASST_JOB)
    assert made.status_code == 201 and leaks(made.json()) == set()
    job = api_owner.get(f"/api/jobs/{made.json()['id']}").json()
    assert job["rates_source"] == "default" and (job["sheet_cost_per_kg"], job["scrap_per_kg"]) == (70, 33)
    explicit = api_owner.post("/api/calc/order", json={**BASE, **RATES}).json()
    assert explicit["amount_rupees"] == 1450
    assert job["amount_rupees"] == explicit["amount_rupees"]
    assert job["sheet_weight_kg"] == pytest.approx(explicit["sheet_weight_kg"])
    assert job["waste_kg"] == pytest.approx(explicit["waste_kg"])
    for k in ("sheet_cost", "margin", "est_scrap_value", "excel_profit"):
        assert job[k] == pytest.approx(explicit[k]), k


def test_owner_omitting_rates_gets_defaults_and_flag_entering_both_is_entered(api_owner):
    set_defaults(api_owner)
    omitted = api_owner.post("/api/jobs", json={**ASST_JOB}).json()
    entered = api_owner.post("/api/jobs", json={**OWNER_JOB, "sheet_cost_per_kg": 80, "scrap_per_kg": 10}).json()
    assert omitted["rates_source"] == "default" and omitted["sheet_cost_per_kg"] == 70
    assert entered["rates_source"] == "entered" and (entered["sheet_cost_per_kg"], entered["scrap_per_kg"]) == (80, 10)
    zero = api_owner.post("/api/jobs", json={**OWNER_JOB, "sheet_cost_per_kg": 0, "scrap_per_kg": 0}).json()
    assert zero["rates_source"] == "entered" and zero["sheet_cost_per_kg"] == 0   # 0 is a value, not "missing"


def test_calc_order_without_rates_uses_defaults_for_both_roles(api_owner, api_asst):
    set_defaults(api_owner)
    want = api_owner.post("/api/calc/order", json={**BASE, **RATES}).json()
    assert api_owner.post("/api/calc/order", json=BASE).json() == want
    got = api_asst.post("/api/calc/order", json=BASE).json()
    assert leaks(got) == set() and got["amount_rupees"] == want["amount_rupees"]
    assert set(want) >= {"sheet_cost", "margin", "est_scrap_value", "excel_profit"}
    assert "profit" not in want and "scrap_value" not in want


@pytest.mark.parametrize("who", ["owner", "asst"])
def test_missing_defaults_are_422_and_create_nothing(api_owner, api_asst, who):
    client = api_owner if who == "owner" else api_asst
    for url, body in (("/api/jobs", ASST_JOB), ("/api/calc/order", BASE)):
        r = client.post(url, json=body)
        assert r.status_code == 422 and "default rates have not been set by the owner" in r.json()["detail"]
    assert api_owner.get("/api/jobs").json() == {"items": [], "total": 0}
    assert api_owner.get("/api/customers").json()["total"] == 0


def test_only_one_default_is_still_missing(api_owner):
    api_owner.put("/api/settings", json={"default_sheet_cost_per_kg": 70})
    assert api_owner.post("/api/jobs", json=ASST_JOB).status_code == 422


@pytest.mark.parametrize("only", ["sheet_cost_per_kg", "scrap_per_kg"])
def test_supplying_only_one_rate_is_422(api_owner, only):
    set_defaults(api_owner)
    body = {**ASST_JOB, only: 50}
    assert api_owner.post("/api/jobs", json=body).status_code == 422
    assert api_owner.post("/api/calc/order", json={**BASE, only: 50}).status_code == 422
    assert api_owner.get("/api/jobs").json()["total"] == 0


@pytest.mark.parametrize("field", ["sheet_cost_per_kg", "scrap_per_kg", "density"])
def test_assistant_owner_only_fields_are_403_everywhere(api_owner, api_asst, field):
    set_defaults(api_owner)
    job = api_owner.post("/api/jobs", json=OWNER_JOB).json()
    before = api_owner.get(f"/api/jobs/{job['id']}").json()
    assert api_asst.post("/api/jobs", json={**ASST_JOB, field: 8}).status_code == 403
    assert api_asst.post("/api/calc/order", json={**BASE, field: 8}).status_code == 403
    r = api_asst.patch(f"/api/jobs/{job['id']}", json={field: 8})
    assert r.status_code == 403 and r.json() == {"detail": "owner only"}
    assert api_owner.get(f"/api/jobs/{job['id']}").json() == before
    assert api_owner.get("/api/jobs").json()["total"] == 1


def test_patch_rates_flips_the_flag_other_patches_keep_it(api_owner):
    set_defaults(api_owner)
    jid = api_owner.post("/api/jobs", json=ASST_JOB).json()["id"]
    kept = api_owner.patch(f"/api/jobs/{jid}", json={"weight_kg": 9.5, "notes": "x"}).json()
    assert kept["rates_source"] == "default" and kept["amount_rupees"] == 1378
    dens = api_owner.patch(f"/api/jobs/{jid}", json={"density": 7.9}).json()
    assert dens["rates_source"] == "default" and dens["density"] == 7.9
    assert dens["sheet_weight_kg"] != kept["sheet_weight_kg"]                       # density recomputed
    assert dens["sheet_cost"] == pytest.approx(dens["sheet_weight_kg"] * 70)
    one = api_owner.patch(f"/api/jobs/{jid}", json={"scrap_per_kg": 40}).json()
    assert one["rates_source"] == "entered" and one["scrap_per_kg"] == 40 and one["sheet_cost_per_kg"] == 70
    assert one["est_scrap_value"] == pytest.approx(one["waste_kg"] * 40)
    assert api_owner.patch(f"/api/jobs/{jid}", json={"weight_kg": 9}).json()["rates_source"] == "entered"
    other = api_owner.post("/api/jobs", json=ASST_JOB).json()["id"]
    assert api_owner.patch(f"/api/jobs/{other}", json={"sheet_cost_per_kg": 75}).json()["rates_source"] == "entered"


# ---------------- job_out shape ----------------
def test_job_out_owner_and_assistant_shapes(api_owner, api_asst):
    set_defaults(api_owner)
    cut = api_owner.post("/api/jobs", json=OWNER_JOB).json()
    extra = api_owner.post("/api/jobs/extra", json={"customer_name": "Test Customer B", "amount_rupees": 500}).json()
    assert "profit" not in cut and "scrap_value" not in cut
    assert (OWNER_KEYS | EVERYONE_KEYS) <= cut.keys() and cut["estimate_id"] is None
    assert cut["margin"] == pytest.approx(cut["amount_rupees"] - cut["sheet_cost"])
    assert cut["excel_profit"] == pytest.approx(cut["margin"] + cut["est_scrap_value"])
    assert (extra["margin"], extra["est_scrap_value"], extra["excel_profit"]) == (500, 0, 500)
    assert extra["kind"] == "extra_cutting" and extra["sheet_cost"] is None
    for a in (api_asst.get(f"/api/jobs/{cut['id']}").json(), api_asst.get(f"/api/jobs/{extra['id']}").json()):
        assert leaks(a) == set() and EVERYONE_KEYS <= a.keys() and "profit" not in a


def test_assistant_responses_are_masked_everywhere(api_owner, api_asst):
    set_defaults(api_owner)
    seed_job = api_owner.post("/api/jobs", json=OWNER_JOB).json()
    api_owner.post("/api/payments", json={"customer_id": seed_job["customer_id"], "job_id": seed_job["id"],
                                          "amount_rupees": 100})
    made = api_asst.post("/api/jobs", json=ASST_JOB)
    calls = [made, api_asst.get("/api/jobs"), api_asst.get("/api/jobs", params={"q": "customer", "status": "DUE",
                                                                              "sort": "amount"}),
             api_asst.get(f"/api/jobs/{seed_job['id']}"), api_asst.patch(f"/api/jobs/{made.json()['id']}",
                                                                          json={"weight_kg": 9}),
             api_asst.post("/api/jobs/extra", json={"customer_name": "Test Customer A", "amount_rupees": 300}),
             api_asst.post("/api/calc/order", json=BASE)]
    for r in calls:
        assert r.status_code < 300, (r.request.url, r.text)
        assert leaks(r.json()) == set(), (r.request.url, leaks(r.json()))
    detail = calls[3].json()
    assert detail["payments"] and leaks(detail["payments"]) == set()


def test_job_detail_includes_payments_newest_first_voided_flagged(api_owner):
    set_defaults(api_owner)
    j = api_owner.post("/api/jobs", json=OWNER_JOB).json()
    p1 = api_owner.post("/api/payments", json={"customer_id": j["customer_id"], "job_id": j["id"],
                                               "amount_rupees": 300, "paid_on": "2026-10-22"}).json()["payments"][0]
    api_owner.post("/api/payments", json={"customer_id": j["customer_id"], "job_id": j["id"], "amount_rupees": 200,
                                          "paid_on": "2026-10-23"})
    api_owner.post(f"/api/payments/{p1['id']}/void", json={"reason": "typo"})
    d = api_owner.get(f"/api/jobs/{j['id']}").json()
    assert [(p["amount_paise"], p["voided"]) for p in d["payments"]] == [(20000, False), (30000, True)]
    assert d["payments"][0]["order_no"] == j["order_no"] and d["paid_paise"] == 20000
    other = api_owner.post("/api/jobs", json=OWNER_JOB).json()
    assert api_owner.get(f"/api/jobs/{other['id']}").json()["payments"] == []


# ---------------- list: filters, paging, sorting ----------------
@pytest.fixture()
def mix(api_owner, api_asst):
    """J1..J5 as described in the comments; returns {name: job_out(owner view)}."""
    set_defaults(api_owner)
    def cut(client, cust, day, weight, rates):
        return client.post("/api/jobs", json={**BASE, **(RATES if rates else {}), "customer_name": cust,
                                               "order_date": day, "weight_kg": weight}).json()
    j = {"J1": cut(api_owner, "Test Customer A", "2026-10-01", 10, True),     # 1450 entered, paid in full
         "J2": cut(api_asst, "Test Customer A", "2026-10-05", 20, False)}     # 2900 default, paid 1000
    j["J3"] = cut(api_owner, "Test Customer B", "2026-10-10", 5, True)         # 725 entered, unpaid
    j["J4"] = api_owner.post("/api/jobs/extra", json={"customer_name": "Test Customer B", "amount_rupees": 500,
                                                     "order_date": "2026-10-15"}).json()      # paid in full
    j["J5"] = cut(api_asst, "Test Customer B", "2026-10-20", 10, False)        # 1450 default, unpaid
    for name, amount in (("J1", 1450), ("J2", 1000), ("J4", 500)):
        api_owner.post("/api/payments", json={"customer_id": j[name]["customer_id"], "job_id": j[name]["id"],
                                              "amount_rupees": amount})
    return j


def pick(j, *names):
    return [j[n]["id"] for n in names]


def test_list_shape_default_sort_and_each_filter_alone(api_owner, mix):
    j = mix
    r = api_owner.get("/api/jobs").json()
    assert set(r) == {"items", "total"} and r["total"] == 5
    assert ids(api_owner.get("/api/jobs")) == pick(j, "J5", "J4", "J3", "J2", "J1")            # order_date desc
    cases = [({"status": "PAID"}, ("J4", "J1")), ({"status": "DUE"}, ("J5", "J3", "J2")),
             ({"kind": "extra_cutting"}, ("J4",)), ({"kind": "cut"}, ("J5", "J3", "J2", "J1")),
             ({"rates_source": "default"}, ("J5", "J2")),
             ({"customer_id": j["J1"]["customer_id"]}, ("J2", "J1")),
             ({"start": "2026-10-05", "end": "2026-10-15"}, ("J3", "J2")),     # end exclusive
             ({"start": "2026-10-15"}, ("J5", "J4")), ({"end": "2026-10-02"}, ("J1",))]
    for params, want in cases:
        got = api_owner.get("/api/jobs", params=params)
        assert ids(got) == pick(j, *want) and got.json()["total"] == len(want), params


def test_list_filters_combined_and_totals_ignore_paging(api_owner, mix):
    j = mix
    cases = [({"status": "DUE", "rates_source": "default", "customer_id": j["J1"]["customer_id"]}, ("J2",)),
             ({"status": "DUE", "customer_id": j["J3"]["customer_id"]}, ("J5", "J3")),
             ({"status": "due", "q": "customer b"}, ("J5", "J3")),
             ({"status": "PAID", "kind": "cut"}, ("J1",)),
             ({"rates_source": "entered", "kind": "cut", "start": "2026-10-02"}, ("J3",)),
             ({"status": "PAID", "end": "2026-10-10"}, ("J1",)),
             ({"status": "PAID", "start": "2026-10-10"}, ("J4",))]
    for params, want in cases:
        got = api_owner.get("/api/jobs", params=params)
        assert ids(got) == pick(j, *want) and got.json()["total"] == len(want), params
    page = api_owner.get("/api/jobs", params={"status": "DUE", "limit": 1, "offset": 1}).json()
    assert [x["id"] for x in page["items"]] == pick(j, "J3") and page["total"] == 3
    assert api_owner.get("/api/jobs", params={"status": "DUE", "offset": 3}).json() == {"items": [], "total": 3}


def test_status_uses_live_payments_only(api_owner, mix):
    j = mix
    pay = api_owner.get(f"/api/jobs/{j['J1']['id']}").json()["payments"][0]
    api_owner.post(f"/api/payments/{pay['id']}/void", json={"reason": "bounced"})
    assert ids(api_owner.get("/api/jobs", params={"status": "PAID"})) == pick(j, "J4")
    api_owner.post("/api/payments", json={"customer_id": j["J2"]["customer_id"], "job_id": j["J2"]["id"],
                                          "amount_rupees": 1900})
    got = api_owner.get("/api/jobs", params={"status": "PAID"})
    assert ids(got) == pick(j, "J4", "J2") and got.json()["total"] == 2


def test_partial_payment_is_due_with_exact_paise_in_list(api_owner, mix):
    row = next(x for x in api_owner.get("/api/jobs", params={"status": "DUE"}).json()["items"]
               if x["id"] == mix["J2"]["id"])
    assert (row["paid_paise"], row["due_paise"], row["status"]) == (100000, 190000, "DUE")


def test_q_matches_name_substring_normalised_and_exact_order_number(api_owner, mix):
    j = mix
    assert ids(api_owner.get("/api/jobs", params={"q": "customer a"})) == pick(j, "J2", "J1")
    assert ids(api_owner.get("/api/jobs", params={"q": "  CUSTOMER    b "})) == pick(j, "J5", "J4", "J3")
    assert ids(api_owner.get("/api/jobs", params={"q": "ust"})).__len__() == 5
    assert ids(api_owner.get("/api/jobs", params={"q": str(j["J3"]["order_no"])})) == pick(j, "J3")
    assert ids(api_owner.get("/api/jobs", params={"q": "99"})) == []
    assert ids(api_owner.get("/api/jobs", params={"q": "%"})) == [] and ids(api_owner.get("/api/jobs", params={"q": "_"})) == []
    assert ids(api_owner.get("/api/jobs", params={"q": "   "})) == pick(j, "J5", "J4", "J3", "J2", "J1")
    assert ids(api_owner.get("/api/jobs", params={"q": "9" * 40})) == []                # no integer overflow


def test_q_digits_is_order_number_equality_not_prefix(api_owner, api_app):
    seed(api_app, 12)
    one = api_owner.get("/api/jobs", params={"q": "1"}).json()
    assert [x["order_no"] for x in one["items"]] == [1] and one["total"] == 1       # not 10, 11, 12
    assert [x["order_no"] for x in api_owner.get("/api/jobs", params={"q": "12"}).json()["items"]] == [12]


def test_sorting_options_and_stable_tie_break(api_owner, mix):
    j = mix
    cases = [({"sort": "order_date", "order": "asc"}, ("J1", "J2", "J3", "J4", "J5")),
             ({"sort": "order_no", "order": "asc"}, ("J1", "J2", "J3", "J4", "J5")),
             ({"sort": "order_no", "order": "desc"}, ("J5", "J4", "J3", "J2", "J1")),
             ({"sort": "amount", "order": "desc"}, ("J2", "J5", "J1", "J3", "J4")),     # J5/J1 tie -> id desc
             ({"sort": "amount", "order": "asc"}, ("J4", "J3", "J1", "J5", "J2")),      # tie -> id asc
             ({"sort": "amount"}, ("J2", "J5", "J1", "J3", "J4"))]
    for params, want in cases:
        assert ids(api_owner.get("/api/jobs", params=params)) == pick(j, *want), params
    for bad in ({"sort": "profit"}, {"order": "sideways"}, {"status": "MAYBE"}, {"kind": "other"},
                {"rates_source": "guess"}):
        assert api_owner.get("/api/jobs", params=bad).status_code == 422, bad


def test_paging_120_rows_is_stable_complete_and_ordered_every_way(api_owner, api_app):
    seed(api_app, 120)
    everything = api_owner.get("/api/jobs", params={"limit": 1000}).json()
    assert everything["total"] == 120 and len(everything["items"]) == 120
    for sort in ("order_date", "order_no", "amount"):
        for order in ("asc", "desc"):
            base = {"sort": sort, "order": order}
            full = ids(api_owner.get("/api/jobs", params={**base, "limit": 1000}))
            paged = []
            for offset in (0, 50, 100, 150):
                page = api_owner.get("/api/jobs", params={**base, "limit": 50, "offset": offset}).json()
                assert page["total"] == 120
                paged += [x["id"] for x in page["items"]]
            assert paged == full and len(set(paged)) == 120, (sort, order)
    by_amount = api_owner.get("/api/jobs", params={"sort": "amount", "order": "asc", "limit": 1000}).json()["items"]
    assert [x["amount_rupees"] for x in by_amount] == sorted(x["amount_rupees"] for x in by_amount)
    default = api_owner.get("/api/jobs").json()
    assert len(default["items"]) == 50 and default["total"] == 120                     # default limit 50
    assert api_owner.get("/api/jobs", params={"limit": 7, "offset": 118}).json()["items"].__len__() == 2


def test_paging_bounds(api_owner):
    for bad in ({"limit": 0}, {"limit": 1001}, {"offset": -1}):
        assert api_owner.get("/api/jobs", params=bad).status_code == 422, bad
    assert api_owner.get("/api/jobs", params={"limit": 1000}).status_code == 200


def test_rates_source_filter_is_owner_only(api_owner, api_asst, mix):
    assert api_asst.get("/api/jobs", params={"rates_source": "default"}).status_code == 403
    assert api_asst.get("/api/jobs", params={"rates_source": "nonsense"}).status_code == 403
    assert api_owner.get("/api/jobs", params={"rates_source": "default"}).status_code == 200


def test_deleted_jobs_are_not_listed_or_counted(api_owner, mix):
    api_owner.post(f"/api/jobs/{mix['J3']['id']}/delete", json={"reason": "dup"})
    got = api_owner.get("/api/jobs", params={"status": "DUE"})
    assert ids(got) == pick(mix, "J5", "J2") and got.json()["total"] == 2


def test_list_runs_a_constant_number_of_queries(api_owner, api_app):
    def count_selects():
        seen = []
        hook = lambda conn, cur, stmt, *a: seen.append(stmt)   # noqa: E731
        event.listen(api_app.state.engine, "before_cursor_execute", hook)
        try:
            assert api_owner.get("/api/jobs", params={"status": "DUE", "q": "customer", "limit": 1000}).status_code == 200
        finally:
            event.remove(api_app.state.engine, "before_cursor_execute", hook)
        return [q for q in seen if q.lstrip().upper().startswith("SELECT") and "FROM jobs" in q]
    seed(api_app, 3)
    small = count_selects()
    seed(api_app, 40)
    assert len(count_selects()) == len(small) <= 3        # page + total (+ the session lookup is not a jobs query)


# ---------------- history ----------------
def test_history_create_update_delete_sequence(api_owner, api_asst):
    set_defaults(api_owner)
    j = api_owner.post("/api/jobs", json=OWNER_JOB).json()
    api_owner.patch(f"/api/jobs/{j['id']}", json={"weight_kg": 9.5})
    api_owner.post("/api/payments", json={"customer_id": j["customer_id"], "job_id": j["id"], "amount_rupees": 100})
    api_owner.post(f"/api/jobs/{j['id']}/delete", json={"reason": "duplicate"})
    other = api_owner.post("/api/jobs", json=OWNER_JOB).json()
    h = api_owner.get(f"/api/jobs/{j['id']}/history")
    assert h.status_code == 200
    body = h.json()
    assert body["total"] == 3 and [i["action"] for i in body["items"]] == ["delete", "update", "create"]
    assert {i["entity"] for i in body["items"]} == {"job"} and {i["entity_id"] for i in body["items"]} == {j["id"]}
    assert {"id", "at", "user", "entity", "entity_id", "action", "before", "after", "changes"} <= body["items"][0].keys()
    assert {i["user"] for i in body["items"]} == {"owner"}
    create, update, delete = body["items"][2], body["items"][1], body["items"][0]
    assert create["before"] is None and create["after"]["order_no"] == j["order_no"]
    ch = {c["field"]: c for c in update["changes"]}
    assert ch["weight_kg"]["after"] == "9.5" and ch["amount_paise"] == {"field": "amount_paise", "before": 145000,
                                                                          "after": 137800}
    assert "customer_id" not in ch and update["before"]["weight_kg"] == "10"
    dch = {c["field"]: c for c in delete["changes"]}
    assert dch["delete_reason"]["after"] == "duplicate" and dch["deleted_at"]["before"] is None
    assert api_owner.get(f"/api/jobs/{other['id']}/history").json()["total"] == 1       # only its own rows
    assert api_owner.get("/api/jobs/99999/history").status_code == 404
    forbidden = api_asst.get(f"/api/jobs/{j['id']}/history")
    assert forbidden.status_code == 403 and set(forbidden.json()) == {"detail"}


def test_history_records_the_acting_user_and_rates_flip(api_owner, api_asst):
    set_defaults(api_owner)
    made = api_asst.post("/api/jobs", json=ASST_JOB).json()
    api_owner.patch(f"/api/jobs/{made['id']}", json={"scrap_per_kg": 20})
    items = api_owner.get(f"/api/jobs/{made['id']}/history").json()["items"]
    assert [(i["action"], i["user"]) for i in items] == [("update", "owner"), ("create", "asst")]
    changed = {c["field"]: c for c in items[0]["changes"]}
    assert changed["rates_source"] == {"field": "rates_source", "before": "default", "after": "entered"}


# ---------------- prefill ----------------
def test_prefill_sources(api_owner, api_asst):
    nothing = api_owner.get("/api/jobs/prefill")
    assert nothing.status_code == 200
    assert nothing.json() == {"sheet_cost_per_kg": None, "scrap_per_kg": None, "source": None, "from_order_no": None}
    api_owner.put("/api/settings", json={"default_sheet_cost_per_kg": 70})
    assert api_owner.get("/api/jobs/prefill").json()["source"] is None               # both defaults or none
    set_defaults(api_owner, 71, 31)
    assert api_owner.get("/api/jobs/prefill").json() == {"sheet_cost_per_kg": 71, "scrap_per_kg": 31,
                                                         "source": "settings", "from_order_no": None}
    api_asst.post("/api/jobs", json=ASST_JOB)                                         # default-rate order never counts
    assert api_owner.get("/api/jobs/prefill").json()["source"] == "settings"
    first = api_owner.post("/api/jobs", json={**OWNER_JOB, "sheet_cost_per_kg": 80, "scrap_per_kg": 12}).json()
    second = api_owner.post("/api/jobs", json={**OWNER_JOB, "sheet_cost_per_kg": 85, "scrap_per_kg": 14}).json()
    assert api_owner.get("/api/jobs/prefill").json() == {"sheet_cost_per_kg": 85, "scrap_per_kg": 14,
                                                         "source": "last_order", "from_order_no": second["order_no"]}
    api_owner.post(f"/api/jobs/{second['id']}/delete", json={"reason": "dup"})
    got = api_owner.get("/api/jobs/prefill").json()
    assert (got["sheet_cost_per_kg"], got["source"], got["from_order_no"]) == (80, "last_order", first["order_no"])
    api_owner.post("/api/jobs/extra", json={"customer_name": "Test Customer A", "amount_rupees": 5})
    assert api_owner.get("/api/jobs/prefill").json()["from_order_no"] == first["order_no"]      # extra has no rates
    adopted = api_asst.post("/api/jobs", json=ASST_JOB).json()
    api_owner.patch(f"/api/jobs/{adopted['id']}", json={"sheet_cost_per_kg": 90})                # owner reviewed it
    assert api_owner.get("/api/jobs/prefill").json()["from_order_no"] == adopted["order_no"]


def test_prefill_is_owner_only_and_not_shadowed_by_job_id_route(api_owner, api_asst):
    assert api_asst.get("/api/jobs/prefill").status_code == 403
    assert api_owner.get("/api/jobs/prefill").status_code == 200       # would be 422 if /jobs/{job_id} matched first


# ---------------- extra cutting edit ----------------
def test_extra_cutting_edit_recomputes_audits_and_trims_overpaid(api_owner):
    ex = api_owner.post("/api/jobs/extra", json={"customer_name": "Test Customer A", "amount_rupees": 500,
                                                 "order_date": "2026-10-01"}).json()
    api_owner.post("/api/payments", json={"customer_id": ex["customer_id"], "job_id": ex["id"], "amount_rupees": 500})
    r = api_owner.patch(f"/api/jobs/{ex['id']}", json={"amount_rupees": 300, "order_date": "2026-10-03",
                                                       "payment_mode_id": 2, "notes": "fixed"})
    assert r.status_code == 200
    got = r.json()
    assert (got["amount_rupees"], got["order_date"], got["payment_mode_id"], got["notes"]) == (300, "2026-10-03", 2, "fixed")
    assert (got["margin"], got["excel_profit"], got["est_scrap_value"]) == (300, 300, 0)
    assert (got["paid_paise"], got["due_paise"], got["status"]) == (30000, 0, "PAID")
    credit = api_owner.get("/api/payments", params={"customer_id": ex["customer_id"]}).json()["items"]
    assert sorted((p["job_id"] is None, p["amount_paise"]) for p in credit) == [(False, 30000), (True, 20000)]
    assert api_owner.get(f"/api/customers/{ex['customer_id']}").json()["credit_paise"] == 20000
    hist = api_owner.get(f"/api/jobs/{ex['id']}/history").json()["items"]
    assert [i["action"] for i in hist] == ["update", "create"]
    fields = {c["field"]: c for c in hist[0]["changes"]}
    assert fields["amount_paise"]["after"] == 30000 and fields["profit"]["after"] == "300"
    assert {"order_date", "payment_mode_id", "notes"} <= fields.keys()
    summary = api_owner.get("/api/reports/summary", params={"start": "2026-10-01", "end": "2026-11-01"}).json()
    assert summary["income_paise"] == 30000 and summary["profit"] == 300


def test_extra_cutting_partial_edit_and_raise_do_not_touch_payments(api_owner):
    ex = api_owner.post("/api/jobs/extra", json={"customer_name": "Test Customer A", "amount_rupees": 500,
                                                 "order_date": "2026-10-01"}).json()
    api_owner.post("/api/payments", json={"customer_id": ex["customer_id"], "job_id": ex["id"], "amount_rupees": 200})
    notes = api_owner.patch(f"/api/jobs/{ex['id']}", json={"notes": "n"}).json()
    assert notes["order_date"] == "2026-10-01" and notes["amount_rupees"] == 500
    up = api_owner.patch(f"/api/jobs/{ex['id']}", json={"amount_rupees": 900}).json()
    assert (up["amount_rupees"], up["paid_paise"], up["due_paise"], up["excel_profit"]) == (900, 20000, 70000, 900)
    assert api_owner.get(f"/api/customers/{ex['customer_id']}").json()["credit_paise"] == 0


@pytest.mark.parametrize("bad", [{"weight_kg": 5}, {"width_in": 3}, {"density": 8}, {"sheet_cost_per_kg": 1},
                                 {"scrap_per_kg": 1}, {"price_per_kg": 9}, {"pieces": 2}, {"thickness_mm": 3},
                                 {"height_in": 2}, {"amount_rupees": 0}, {"amount_rupees": -5},
                                 {"amount_rupees": 5, "weight_kg": 5}, {"payment_mode_id": 999}])
def test_extra_cutting_edit_rejects_cut_fields_and_bad_values(api_owner, bad):
    ex = api_owner.post("/api/jobs/extra", json={"customer_name": "Test Customer A", "amount_rupees": 500}).json()
    assert api_owner.patch(f"/api/jobs/{ex['id']}", json=bad).status_code == 422
    assert bare(api_owner.get(f"/api/jobs/{ex['id']}").json()) == ex
    assert api_owner.get(f"/api/jobs/{ex['id']}/history").json()["total"] == 1


def test_cut_order_cannot_take_an_amount_edit(api_owner):
    set_defaults(api_owner)
    j = api_owner.post("/api/jobs", json=OWNER_JOB).json()
    assert api_owner.patch(f"/api/jobs/{j['id']}", json={"amount_rupees": 5}).status_code == 422
    assert bare(api_owner.get(f"/api/jobs/{j['id']}").json()) == j


def test_assistant_can_edit_extra_cutting_but_not_owner_fields(api_owner, api_asst):
    ex = api_asst.post("/api/jobs/extra", json={"customer_name": "Test Customer A", "amount_rupees": 500}).json()
    r = api_asst.patch(f"/api/jobs/{ex['id']}", json={"amount_rupees": 450, "notes": "adj"})
    assert r.status_code == 200 and r.json()["amount_rupees"] == 450 and leaks(r.json()) == set()
    assert api_asst.patch(f"/api/jobs/{ex['id']}", json={"scrap_per_kg": 1}).status_code == 403
    assert api_asst.patch(f"/api/jobs/{ex['id']}", json={"density": 8}).status_code == 403
    assert api_owner.get(f"/api/jobs/{ex['id']}").json()["margin"] == 450


# ---------------- delete detaches payments (API level) ----------------
def test_delete_detaches_payments_to_credit_and_cash_totals_do_not_move(api_owner):
    set_defaults(api_owner)
    j = api_owner.post("/api/jobs", json=OWNER_JOB).json()
    api_owner.post("/api/payments", json={"customer_id": j["customer_id"], "job_id": j["id"], "amount_rupees": 400})
    before = api_owner.get(f"/api/customers/{j['customer_id']}").json()
    assert (before["collected_paise"], before["credit_paise"], before["outstanding_paise"]) == (40000, 0, 105000)
    assert api_owner.post(f"/api/jobs/{j['id']}/delete", json={"reason": "dup"}).status_code == 200
    after = api_owner.get(f"/api/customers/{j['customer_id']}").json()
    assert (after["collected_paise"], after["credit_paise"], after["outstanding_paise"]) == (40000, 40000, 0)
    assert api_owner.get(f"/api/jobs/{j['id']}").status_code == 404
    assert api_owner.get("/api/jobs").json() == {"items": [], "total": 0}
    pays = api_owner.get("/api/payments", params={"customer_id": j["customer_id"]}).json()["items"]
    assert [(p["job_id"], p["amount_paise"]) for p in pays] == [(None, 40000)]
