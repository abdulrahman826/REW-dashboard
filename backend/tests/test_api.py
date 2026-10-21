import pytest
from fastapi.testclient import TestClient

from rinaaz.api import create_app
from rinaaz.cli import create_user

JOB = dict(customer_name="Test Customer A", order_date="2026-10-21", width_in=12, height_in=48, thickness_mm=2, pieces=2,
           weight_kg=10, price_per_kg=145, sheet_cost_per_kg=70, scrap_per_kg=33, density=7.9)


@pytest.fixture()
def app(tmp_path):
    url = f"sqlite:///{tmp_path / 'api.db'}"
    create_user(url, "owner", "owner", "ownerpass1")
    create_user(url, "asst", "assistant", "asstpass12")
    return create_app(url, secret_key="test-secret-test-secret")


def login(app, user, pw):
    c = TestClient(app)
    assert c.post("/api/login", json={"username": user, "password": pw}).status_code == 200
    return c


@pytest.fixture()
def owner(app):
    return login(app, "owner", "ownerpass1")


@pytest.fixture()
def asst(app):
    return login(app, "asst", "asstpass12")


def test_requires_login(app):
    c = TestClient(app)
    assert c.get("/api/me").status_code == 401
    assert c.post("/api/login", json={"username": "owner", "password": "bad"}).status_code == 401


def test_logout_ends_session(owner):
    owner.post("/api/logout")
    assert owner.get("/api/me").status_code == 401


def test_reference_data(owner):
    r = owner.get("/api/reference").json()
    assert r["density"] == 8.2 and 2.5 in r["thickness_mm"] and len(r["payment_modes"]) == 3


def test_calc_order_preview_matches_workbook(owner):
    body = {k: v for k, v in JOB.items() if k not in ("customer_name", "order_date")}
    r = owner.post("/api/calc/order", json=body).json()
    assert r["amount_rupees"] == 1450 and abs(r["excel_profit"] - 685.511062528) < 1e-6


def test_calc_rejects_bad_input_with_422(owner):
    body = {k: v for k, v in JOB.items() if k not in ("customer_name", "order_date")} | {"pieces": 0}
    assert owner.post("/api/calc/order", json=body).status_code == 422


def test_estimate_preview_and_save(owner):
    body = dict(pieces=2, side_a_in=9, side_b_in=88, thickness_mm=3, density=8.2, sell_per_kg=200,
                sheet_cost_per_kg=86, scrap_per_kg=33, loss_share=0.3)
    assert abs(owner.post("/api/calc/estimate", json=body).json()["total_weight_kg"] - 25.139562624) < 1e-6
    assert owner.post("/api/estimates", json=body).status_code == 201


ASST_JOB = {k: v for k, v in JOB.items() if k not in ("density", "sheet_cost_per_kg", "scrap_per_kg")}
ASST_CALC = {k: v for k, v in ASST_JOB.items() if k not in ("customer_name", "order_date")}


def set_defaults(owner):
    assert owner.put("/api/settings", json={"default_sheet_cost_per_kg": 70, "default_scrap_per_kg": 33}).status_code == 200


def test_job_lifecycle_and_assistant_cannot_see_profit(owner, asst):
    set_defaults(owner)
    created = owner.post("/api/jobs", json=JOB)
    assert created.status_code == 201 and created.json()["status"] == "DUE" and "excel_profit" in created.json()
    jid = created.json()["id"]
    a = asst.get(f"/api/jobs/{jid}").json()
    assert "profit" not in a and "sheet_cost" not in a and "scrap_value" not in a and a["amount_rupees"] == 1450
    assert "profit" not in asst.get("/api/jobs").json()["items"][0]
    r = asst.post("/api/calc/order", json=ASST_CALC)
    assert r.status_code == 200 and r.json().keys().isdisjoint({"profit", "margin", "sheet_cost", "scrap_value",
                                                                 "excel_profit", "est_scrap_value"})


def test_assistant_can_create_but_not_delete_or_report(owner, asst):
    set_defaults(owner)
    assert asst.post("/api/jobs", json=JOB).status_code == 403   # assistants cannot set density or rates
    jid = asst.post("/api/jobs", json=ASST_JOB).json()["id"]
    assert asst.post(f"/api/jobs/{jid}/delete", json={"reason": "x"}).status_code == 403
    assert asst.get("/api/reports/summary", params={"start": "2026-10-01", "end": "2026-11-01"}).status_code == 403
    assert asst.patch(f"/api/jobs/{jid}", json={"density": 7.9}).status_code == 403
    assert owner.post(f"/api/jobs/{jid}/delete", json={"reason": "duplicate"}).status_code == 200
    assert asst.get(f"/api/jobs/{jid}").status_code == 404


def test_patch_keeps_date_and_recomputes(owner):
    jid = owner.post("/api/jobs", json=JOB).json()["id"]
    r = owner.patch(f"/api/jobs/{jid}", json={"weight_kg": 9.5}).json()
    assert r["order_date"] == "2026-10-21" and r["amount_rupees"] == 1378


def test_payment_flow_and_dues(owner):
    j = owner.post("/api/jobs", json=JOB).json()
    assert [d["name"] for d in owner.get("/api/dues").json()["items"]] == ["Test Customer A"]
    r = owner.post("/api/payments", json={"customer_id": j["customer_id"], "amount_rupees": 1450})
    assert r.status_code == 201
    assert owner.get(f"/api/jobs/{j['id']}").json()["status"] == "PAID"
    assert owner.get("/api/dues").json()["items"] == []
    assert owner.get("/api/jobs", params={"status": "paid"}).json()["items"][0]["id"] == j["id"]


def test_extra_cutting_and_summary(owner):
    owner.post("/api/jobs", json=JOB)
    assert owner.post("/api/jobs/extra", json={"customer_name": "Test Customer B", "order_date": "2026-10-21",
                                               "amount_rupees": 500}).status_code == 201
    s = owner.get("/api/reports/summary", params={"start": "2026-10-01", "end": "2026-11-01"}).json()
    assert s["income_paise"] == 195000 and abs(s["profit"] - 1127.99390208) < 1e-6   # D-1: 627.99390208 cut margin + 500 extra
    assert len(owner.get("/api/reports/weekly", params={"start": "2026-10-01", "weeks": 4}).json()) == 4
    assert len(owner.get("/api/reports/monthly", params={"year": 2026}).json()) == 12


def test_customer_search(owner):
    owner.post("/api/customers", json={"name": "Test Customer C", "phone": "1"})
    assert [c["name"] for c in owner.get("/api/customers", params={"q": "customer c"}).json()["items"]] == ["Test Customer C"]


def test_estimate_can_be_read_back_and_linked_to_an_order(owner):
    body = dict(pieces=2, side_a_in=9, side_b_in=88, thickness_mm=3, sell_per_kg=200, sheet_cost_per_kg=86,
                scrap_per_kg=33, loss_share=0.3)
    eid = owner.post("/api/estimates", json=body).json()["id"]
    got = owner.get(f"/api/estimates/{eid}").json()
    assert got["inputs"]["density"] == "8.2" and owner.get("/api/estimates/999").status_code == 404
    assert owner.post("/api/jobs", json={**JOB, "estimate_id": eid}).status_code == 201
