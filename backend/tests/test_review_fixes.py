"""Whole-phase review fixes (Plan 2A): merged customers, validation errors, customer race, bounds."""
import io
import threading

import pytest
from fastapi.testclient import TestClient
from openpyxl import load_workbook
from sqlalchemy import func, select

from rinaaz import cli, services as svc
from rinaaz.db import init_db, make_engine, make_session_factory
from rinaaz.models import AuditLog, Customer, Payment

ORDER = dict(width_in=12, height_in=48, thickness_mm=2, pieces=2, weight_kg=10, price_per_kg=145,
             sheet_cost_per_kg=70, scrap_per_kg=33, density=7.9, order_date="2026-10-21")


# ---------- 1. merged-away customer ids are 404 on every write path ----------
@pytest.fixture()
def merged(api_owner):
    a = api_owner.post("/api/jobs", json={**ORDER, "customer_name": "Test Customer A"}).json()
    b = api_owner.post("/api/jobs", json={**ORDER, "customer_name": "Test Customer B"}).json()
    api_owner.post("/api/payments", json={"customer_id": b["customer_id"], "amount_rupees": 500})   # B holds credit
    assert api_owner.post(f"/api/customers/{b['customer_id']}/merge", json={"into_id": a["customer_id"]}).status_code == 200
    return a["customer_id"], b["customer_id"]


def counts(app):
    with app.state.session_factory() as s:
        return s.scalar(select(func.count()).select_from(Payment)), s.scalar(select(func.count()).select_from(AuditLog))


@pytest.mark.parametrize("who", ["api_owner", "api_asst"])
def test_merged_away_customer_id_is_404_for_payments_and_apply_credit(who, request, api_app, merged):
    c = request.getfixturevalue(who)
    gone = merged[1]
    before = counts(api_app)
    for body in ({"customer_id": gone, "amount_rupees": 100},
                 {"customer_id": gone, "amount_rupees": 100, "job_id": 1}):
        r = c.post("/api/payments", json=body)
        assert r.status_code == 404, r.text
    assert c.post(f"/api/customers/{gone}/apply-credit").status_code == 404
    assert counts(api_app) == before


def test_live_customer_still_takes_payments(api_owner, merged):
    assert api_owner.post("/api/payments", json={"customer_id": merged[0], "amount_rupees": 100}).status_code == 201
    assert api_owner.post(f"/api/customers/{merged[0]}/apply-credit").status_code == 200


# ---------- 2. validation errors are plain words, never echo input ----------
def test_body_validation_error_shape(api_owner):
    r = api_owner.post("/api/jobs", json={**ORDER, "customer_name": "Test Customer A", "pieces": 0})
    assert r.status_code == 422
    body = r.json()
    assert body["detail"] == "pieces: must be at least 1"
    assert body["errors"] == [{"field": "pieces", "message": "must be at least 1"}]


def test_several_fields_and_types(api_owner):
    bad = {**ORDER, "customer_name": "Test Customer A", "pieces": "many", "width_in": "wide", "weight_kg": -1,
           "order_date": "yesterday", "height_in": None}
    del bad["thickness_mm"]
    r = api_owner.post("/api/jobs", json=bad)
    assert r.status_code == 422
    errs = {e["field"]: e["message"] for e in r.json()["errors"]}
    assert errs["thickness_mm"] == "is required"
    assert errs["pieces"] == "must be a valid whole number"
    assert errs["width_in"] == "must be a valid number"
    assert errs["weight_kg"] == "must be greater than 0"
    assert errs["order_date"] == "must be a valid date (YYYY-MM-DD)"
    assert "height_in" in errs
    assert r.json()["detail"] == f"{r.json()['errors'][0]['field']}: {r.json()['errors'][0]['message']}"


def test_upper_bound_and_length_messages(api_owner):
    r = api_owner.post("/api/jobs", json={**ORDER, "customer_name": "Test Customer A", "pieces": 2_000_000,
                                          "notes": "x" * 501})
    errs = {e["field"]: e["message"] for e in r.json()["errors"]}
    assert errs["pieces"] == "must be at most 1000000"
    assert errs["notes"] == "must be at most 500 characters"
    r = api_owner.post("/api/jobs/extra", json={"customer_name": "", "amount_rupees": 5})
    assert {e["field"]: e["message"] for e in r.json()["errors"]} == {"customer_name": "must be at least 1 character"}


def test_query_and_path_params(api_owner):
    r = api_owner.get("/api/jobs", params={"limit": 0})
    assert r.status_code == 422 and r.json()["errors"] == [{"field": "limit", "message": "must be at least 1"}]
    r = api_owner.get("/api/payments", params={"start": "2026-13-45"})
    assert r.status_code == 422 and r.json()["errors"][0] == {"field": "start",
                                                              "message": "must be a valid date (YYYY-MM-DD)"}
    r = api_owner.get("/api/jobs/abc")
    assert r.status_code == 422 and r.json()["errors"][0]["field"] == "job_id"


def test_missing_and_malformed_body(api_owner):
    r = api_owner.post("/api/payments", json={})
    assert {e["field"] for e in r.json()["errors"]} == {"customer_id", "amount_rupees"}
    r = api_owner.post("/api/payments", content=b"{not json", headers={"content-type": "application/json"})
    assert r.status_code == 422 and isinstance(r.json()["detail"], str) and r.json()["errors"]


def test_validation_errors_never_echo_input(api_owner, api_asst):
    secret = "SECRET-VALUE-123"
    for c, path, body in ((api_owner, "/api/jobs", {**ORDER, "customer_name": secret, "pieces": secret}),
                          (api_asst, "/api/jobs", {**ORDER, "customer_name": secret, "weight_kg": secret}),
                          (api_owner, "/api/customers", {"name": secret, "phone": secret * 10})):
        r = c.post(path, json=body)
        assert r.status_code == 422 and secret not in r.text and '"input"' not in r.text and '"loc"' not in r.text
        assert set(r.json()) == {"detail", "errors"}


def test_assistant_gets_same_shape_and_anonymous_still_401(api_app, api_asst):
    r = api_asst.post("/api/jobs", json={**ORDER, "customer_name": "Test Customer A", "pieces": 0})
    assert r.status_code == 422 and r.json()["detail"] == "pieces: must be at least 1"
    anon = TestClient(api_app)
    assert anon.post("/api/jobs", json={"pieces": 0}).status_code == 401
    assert anon.get("/api/jobs", params={"limit": 0}).status_code == 401
    assert anon.post("/api/payments", json={}).status_code == 401
    assert anon.get("/api/reports/summary", params={"start": "bad"}).status_code == 401


def test_service_level_422_keeps_plain_detail(api_owner):
    r = api_owner.post("/api/jobs/extra", json={"customer_name": "Test Customer A", "amount_rupees": 5,
                                                "payment_mode_id": 9999})
    assert r.status_code == 422 and set(r.json()) == {"detail"} and isinstance(r.json()["detail"], str)


# ---------- 3. concurrent first orders for a new customer ----------
def test_concurrent_new_customer_creates_one_row(tmp_path):
    eng = make_engine(f"sqlite:///{tmp_path / 'race.db'}")
    init_db(eng)
    factory = make_session_factory(eng)
    names = [f"Test  Customer RACE {n}" for n in range(12)]
    errors, ids = [], {n: [] for n in names}

    def worker(name, barrier):
        with factory() as s:
            barrier.wait()
            try:
                ids[name].append(svc.get_or_create_customer(s, None, name).id)
                s.commit()
            except Exception as exc:   # noqa: BLE001 - reported by the test
                s.rollback()
                errors.append(exc)

    for name in names:
        barrier = threading.Barrier(2)
        threads = [threading.Thread(target=worker, args=(name, barrier)) for _ in range(2)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
    assert errors == []
    assert all(len(v) == 2 and v[0] == v[1] for v in ids.values())
    with factory() as s:
        assert s.scalar(select(func.count()).select_from(Customer)) == len(names)


# ---------- MINOR (a) bounds on create schemas ----------
@pytest.mark.parametrize("path,body,field", [
    ("/api/jobs/extra", {"customer_name": "N" * 121, "amount_rupees": 5}, "customer_name"),
    ("/api/jobs/extra", {"customer_name": "   ", "amount_rupees": 5}, "customer_name"),
    ("/api/jobs/extra", {"customer_name": "Test Customer A", "amount_rupees": 5, "notes": "n" * 501}, "notes"),
    ("/api/customers", {"name": "N" * 121}, "name"),
    ("/api/customers", {"name": "Test Customer A", "phone": "1" * 33}, "phone"),
    ("/api/customers", {"name": "Test Customer A", "place": "p" * 81}, "place"),
])
def test_create_bounds(api_owner, path, body, field):
    r = api_owner.post(path, json=body)
    assert r.status_code == 422 and field in {e["field"] for e in r.json()["errors"]}


def test_create_bounds_accept_limits_and_strip(api_owner):
    r = api_owner.post("/api/jobs/extra", json={"customer_name": "  " + "N" * 120 + "  ", "amount_rupees": 5,
                                                "notes": "n" * 500})
    assert r.status_code == 201
    assert api_owner.post("/api/customers", json={"name": "Test Customer A", "phone": "1" * 32,
                                                  "place": "p" * 80}).status_code == 200


def test_delete_reason_is_bounded_like_void(api_owner):
    j = api_owner.post("/api/jobs", json={**ORDER, "customer_name": "Test Customer A"}).json()
    for reason in ("", "   ", "r" * 501):
        r = api_owner.post(f"/api/jobs/{j['id']}/delete", json={"reason": reason})
        assert r.status_code == 422 and r.json()["errors"][0]["field"] == "reason"
    assert api_owner.post(f"/api/jobs/{j['id']}/delete", json={"reason": " duplicate "}).status_code == 200


# ---------- MINOR (b) PATCH /jobs notes can be cleared ----------
def test_patch_job_clears_notes_but_ignores_other_nulls(api_owner):
    j = api_owner.post("/api/jobs", json={**ORDER, "customer_name": "Test Customer A", "notes": "hello",
                                          "payment_mode_id": 1}).json()
    r = api_owner.patch(f"/api/jobs/{j['id']}", json={"notes": None, "pieces": None})
    assert r.status_code == 200 and r.json()["notes"] is None and r.json()["pieces"] == 2
    assert r.json()["payment_mode_id"] == 1
    r = api_owner.patch(f"/api/jobs/{j['id']}", json={"pieces": 3})                     # notes left alone when absent
    assert r.json()["pieces"] == 3
    api_owner.patch(f"/api/jobs/{j['id']}", json={"notes": "again"})
    assert api_owner.patch(f"/api/jobs/{j['id']}", json={"pieces": 4}).json()["notes"] == "again"
    r = api_owner.patch(f"/api/jobs/{j['id']}", json={"payment_mode_id": None})
    assert r.status_code == 200 and r.json()["payment_mode_id"] is None


def test_patch_extra_cutting_clears_notes(api_owner):
    j = api_owner.post("/api/jobs/extra", json={"customer_name": "Test Customer A", "amount_rupees": 50,
                                                "notes": "x"}).json()
    r = api_owner.patch(f"/api/jobs/{j['id']}", json={"notes": None})
    assert r.status_code == 200 and r.json()["notes"] is None


# ---------- MINOR (c) orders export clamps unrealized scrap at >= 0 ----------
def test_orders_export_scrap_total_counts_only_positive_orders(api_owner):
    api_owner.post("/api/jobs", json={**ORDER, "customer_name": "Test Customer A"})
    api_owner.post("/api/jobs", json={**ORDER, "customer_name": "Test Customer C", "weight_kg": 500})   # negative waste
    jobs = api_owner.get("/api/jobs", params={"limit": 100}).json()["items"]
    values = [float(x["est_scrap_value"]) for x in jobs]
    assert any(v < 0 for v in values) and any(v > 0 for v in values)
    ws = load_workbook(io.BytesIO(api_owner.get("/api/export/orders.xlsx").content)).active
    col = [c.column_letter for c in ws[1] if c.value == "Est. unrealized scrap value"][0]
    last = 1 + len(jobs)
    assert ws[f"{col}{last + 1}"].value == f'=SUMIF({col}2:{col}{last},">0")'
    assert [ws[f"{col}{r}"].value for r in range(2, last + 1)] == pytest.approx([float(x["est_scrap_value"]) for x in jobs])


# ---------- MINOR (d) summary range ----------
def test_summary_rejects_empty_or_reversed_range(api_owner):
    for q in ({"start": "2026-10-05", "end": "2026-10-05"}, {"start": "2026-10-06", "end": "2026-10-05"}):
        r = api_owner.get("/api/reports/summary", params=q)
        assert r.status_code == 422 and isinstance(r.json()["detail"], str)
        assert api_owner.get("/api/reports/series", params={**q, "granularity": "day"}).status_code == 422
    assert api_owner.get("/api/reports/summary", params={"start": "2026-10-05", "end": "2026-10-06"}).status_code == 200
    assert api_owner.get("/api/reports/daily", params={"date": "2026-10-05"}).status_code == 200


# ---------- MINOR (e) CLI create-user duplicates ----------
def test_cli_create_user_rejects_case_insensitive_duplicate(tmp_path):
    url = f"sqlite:///{tmp_path / 'cli.db'}"
    cli.create_user(url, "Alice", "assistant", "password123")
    with pytest.raises(SystemExit, match="already"):
        cli.create_user(url, "alice", "assistant", "password123")
    with pytest.raises(SystemExit, match="8"):
        cli.create_user(url, "bob", "assistant", "short")
    with pytest.raises(SystemExit):
        cli.create_user(url, "ab", "assistant", "password123")
