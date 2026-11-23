"""Settings, reference data, thickness and payment-mode endpoints."""
from fastapi.testclient import TestClient

from rinaaz.models import AuditLog, Payment, PaymentMode

from test_authorization import JOB, leaked_keys


def audits(app):
    with app.state.session_factory() as s:
        return [(a.before, a.after, a.action) for a in s.query(AuditLog).filter_by(entity="setting").order_by(AuditLog.id)]


# ---- GET /reference ----
def test_reference_shape_for_both_roles(api_owner, api_asst):
    for c in (api_owner, api_asst):
        r = c.get("/api/reference").json()
        assert set(r) == {"density", "thickness_mm", "payment_modes", "business", "rates_configured", "rounding"}
        assert r["density"] == 8.2 and r["rounding"] == "half-up (provisional)"
        assert r["thickness_mm"] == sorted(r["thickness_mm"]) and r["thickness_mm"][0] == 1
        assert [m["name"] for m in r["payment_modes"]] == ["Phone Pay", "Google Pay", "Cash", "UPI", "Bank transfer",
                                                         "NEFT/IMPS/RTGS", "Cheque", "Other"]
        assert all(set(m) == {"id", "name"} for m in r["payment_modes"])
        assert r["business"] == {"name": "", "address": "", "phone": "", "quote_footer": ""}
        assert r["rates_configured"] is False


def test_reference_never_exposes_rate_values(api_owner, api_asst):
    r = api_owner.put("/api/settings", json={"default_sheet_cost_per_kg": 86.5, "default_scrap_per_kg": 33.25})
    assert r.status_code == 200
    for c in (api_owner, api_asst):
        ref = c.get("/api/reference")
        assert ref.json()["rates_configured"] is True
        assert leaked_keys(ref.json()) == set()
        assert "86.5" not in ref.text and "33.25" not in ref.text and "default_" not in ref.text


def test_rates_configured_needs_both_rates(api_owner, api_asst):
    api_owner.put("/api/settings", json={"default_scrap_per_kg": 33})
    assert api_asst.get("/api/reference").json()["rates_configured"] is False
    api_owner.put("/api/settings", json={"default_sheet_cost_per_kg": 0})
    assert api_asst.get("/api/reference").json()["rates_configured"] is True


# ---- GET/PUT /settings ----
def test_get_settings_defaults(api_owner):
    r = api_owner.get("/api/settings").json()
    assert r["density"] == 8.2 and r["default_sheet_cost_per_kg"] is None and r["default_scrap_per_kg"] is None
    assert r["business"] == {"name": "", "address": "", "phone": "", "quote_footer": ""}
    assert [t["mm"] for t in r["thickness"]][:3] == [1, 1.6, 2] and set(r["thickness"][0]) == {"id", "mm"}
    assert [(m["name"], m["active"]) for m in r["payment_modes"]] == [
        (n, True) for n in ("Phone Pay", "Google Pay", "Cash", "UPI", "Bank transfer", "NEFT/IMPS/RTGS", "Cheque", "Other")]
    assert r["session_hours"] == 12 and "backup_dir" in r


def test_put_settings_updates_and_partial(api_owner, api_asst):
    body = {"density": 7.85, "business": {"name": "Test Works", "address": "1 Test Road", "phone": "000", "quote_footer": "Thanks"},
            "default_sheet_cost_per_kg": 70, "default_scrap_per_kg": 30}
    r = api_owner.put("/api/settings", json=body)
    assert r.status_code == 200
    assert r.json() == api_owner.get("/api/settings").json()
    got = api_owner.get("/api/settings").json()
    assert got["density"] == 7.85 and got["business"]["name"] == "Test Works" and got["default_sheet_cost_per_kg"] == 70
    api_owner.put("/api/settings", json={"business": {"phone": "111"}})   # partial: other business fields untouched
    got = api_owner.get("/api/settings").json()
    assert got["business"] == {"name": "Test Works", "address": "1 Test Road", "phone": "111", "quote_footer": "Thanks"}
    assert got["density"] == 7.85 and got["default_scrap_per_kg"] == 30
    ref = api_asst.get("/api/reference").json()
    assert ref["density"] == 7.85 and ref["business"]["phone"] == "111"


def test_put_settings_audits_each_changed_key(api_app, api_owner):
    api_owner.put("/api/settings", json={"density": 7.9, "business": {"name": "A"}, "default_scrap_per_kg": 30})
    api_owner.put("/api/settings", json={"density": 7.9, "business": {"name": "A"}})   # unchanged: no rows
    rows = audits(api_app)
    assert sorted(next(iter(after)) for _, after, _ in rows) == ["business_name", "default_scrap_per_kg", "density"]
    assert ({"density": "8.2"}, {"density": "7.9"}, "update") in rows


def test_put_settings_invalid_is_422_and_changes_nothing(api_app, api_owner):
    for bad in ({"density": "abc"}, {"density": 0}, {"density": 101}, {"default_sheet_cost_per_kg": -1},
                {"default_scrap_per_kg": "x"}, {"business": {"name": 5}}, {"business": {"bogus": "x"}}):
        assert api_owner.put("/api/settings", json=bad).status_code == 422, bad
    mixed = api_owner.put("/api/settings", json={"business": {"name": "Z"}, "default_scrap_per_kg": -5})
    assert mixed.status_code == 422
    assert api_owner.get("/api/settings").json()["business"]["name"] == ""
    assert audits(api_app) == []


def test_density_is_default_for_new_jobs(api_owner):
    body = {k: v for k, v in JOB.items() if k != "density"}
    api_owner.put("/api/settings", json={"density": 7.5})
    assert api_owner.get("/api/reference").json()["density"] == 7.5
    assert api_owner.post("/api/jobs", json=body).json()["density"] == 7.5


def test_assistant_forbidden_on_all_settings_routes(api_asst, api_owner):
    calls = [api_asst.get("/api/settings"), api_asst.put("/api/settings", json={"density": 9}),
             api_asst.post("/api/settings/thickness", json={"mm": 7}), api_asst.delete("/api/settings/thickness/1"),
             api_asst.post("/api/settings/payment-modes", json={"name": "Card"}),
             api_asst.patch("/api/settings/payment-modes/1", json={"active": False})]
    assert [r.status_code for r in calls] == [403] * 6
    assert all(set(r.json()) == {"detail"} for r in calls)
    assert api_owner.get("/api/settings").json()["density"] == 8.2
    assert len(api_owner.get("/api/settings").json()["thickness"]) == 11


def test_anonymous_gets_401(api_app):
    c = TestClient(api_app)
    assert c.get("/api/settings").status_code == 401 and c.put("/api/settings", json={}).status_code == 401


# ---- thickness ----
def test_thickness_add_duplicate_delete(api_owner, api_asst):
    r = api_owner.post("/api/settings/thickness", json={"mm": 7})
    assert r.status_code == 201 and r.json()["mm"] == 7
    tid = r.json()["id"]
    assert 7 in api_asst.get("/api/reference").json()["thickness_mm"]
    assert api_owner.post("/api/settings/thickness", json={"mm": 7}).status_code == 409
    assert api_owner.post("/api/settings/thickness", json={"mm": "7.0"}).status_code == 409   # same number
    assert api_owner.post("/api/settings/thickness", json={"mm": "2.50"}).status_code == 409   # seeded 2.5
    for bad in (0, -1, "x", 1001):
        assert api_owner.post("/api/settings/thickness", json={"mm": bad}).status_code == 422, bad
    assert api_owner.delete(f"/api/settings/thickness/{tid}").status_code == 200
    assert 7 not in api_owner.get("/api/reference").json()["thickness_mm"]
    assert api_owner.delete(f"/api/settings/thickness/{tid}").status_code == 404


def test_thickness_list_stays_sorted(api_owner):
    for mm in (9, 0.5, "3.25"):
        api_owner.post("/api/settings/thickness", json={"mm": mm})
    t = api_owner.get("/api/reference").json()["thickness_mm"]
    assert t == sorted(t) and t[0] == 0.5 and 3.25 in t and 9 in t
    assert [x["mm"] for x in api_owner.get("/api/settings").json()["thickness"]] == t


def test_thickness_changes_are_audited(api_app, api_owner):
    tid = api_owner.post("/api/settings/thickness", json={"mm": 7}).json()["id"]
    api_owner.delete(f"/api/settings/thickness/{tid}")
    assert [a for *_, a in audits(api_app)] == ["create", "delete"]


# ---- payment modes ----
def test_payment_mode_add_rename_deactivate(api_app, api_owner, api_asst):
    r = api_owner.post("/api/settings/payment-modes", json={"name": "Card"})
    assert r.status_code == 201 and r.json()["name"] == "Card" and r.json()["active"] is True
    mid = r.json()["id"]
    assert api_owner.post("/api/settings/payment-modes", json={"name": "card"}).status_code == 409
    assert api_owner.post("/api/settings/payment-modes", json={"name": "  "}).status_code == 422
    assert api_owner.patch(f"/api/settings/payment-modes/{mid}", json={"name": "Cash"}).status_code == 409
    assert api_owner.patch(f"/api/settings/payment-modes/{mid}", json={"name": "Debit Card"}).json()["name"] == "Debit Card"
    assert api_owner.patch("/api/settings/payment-modes/999", json={"name": "x"}).status_code == 404
    assert api_owner.patch(f"/api/settings/payment-modes/{mid}", json={"active": False}).json()["active"] is False
    assert mid not in [m["id"] for m in api_asst.get("/api/reference").json()["payment_modes"]]
    assert mid in [m["id"] for m in api_owner.get("/api/settings").json()["payment_modes"]]   # owner still lists it
    api_owner.patch(f"/api/settings/payment-modes/{mid}", json={"active": True})
    assert mid in [m["id"] for m in api_asst.get("/api/reference").json()["payment_modes"]]
    assert len(audits(api_app)) == 4   # create, rename, deactivate, activate


def test_deactivated_mode_still_resolves_for_old_records(api_app, api_owner):
    job = api_owner.post("/api/jobs", json={**JOB, "payment_mode_id": 3, "paid": True}).json()
    pay = api_owner.post("/api/payments", json={"customer_id": job["customer_id"], "amount_rupees": 50, "mode_id": 3})
    assert pay.status_code == 201
    api_owner.patch("/api/settings/payment-modes/3", json={"active": False})
    assert 3 not in [m["id"] for m in api_owner.get("/api/reference").json()["payment_modes"]]
    assert api_owner.get(f"/api/jobs/{job['id']}").json()["payment_mode_id"] == 3
    with api_app.state.session_factory() as s:
        p = s.query(Payment).filter(Payment.mode_id == 3).first()
        assert p is not None and s.get(PaymentMode, p.mode_id).name == "Cash"
    listed = {m["id"]: m for m in api_owner.get("/api/settings").json()["payment_modes"]}
    assert listed[3] == {"id": 3, "name": "Cash", "active": False}
