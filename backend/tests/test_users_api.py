"""Users, own-password change and the health endpoint."""
from rinaaz.db import SCHEMA_VERSION
import pytest
from fastapi.testclient import TestClient

from rinaaz import users as users_svc
from rinaaz.models import AuditLog, User
from rinaaz.security import verify_password

from conftest import api_login


def audits(app):
    with app.state.session_factory() as s:
        return [(a.action, a.entity_id, a.before, a.after) for a in s.query(AuditLog).filter_by(entity="user").order_by(AuditLog.id)]


def uid(c, name):
    return next(u["id"] for u in c.get("/api/users").json() if u["username"] == name)


# ---- health ----
def test_health_needs_no_cookie_and_returns_no_data(api_app):
    r = TestClient(api_app).get("/api/health")
    assert r.status_code == 200 and r.json() == {"status": "ok", "schema_version": SCHEMA_VERSION}


# ---- list / create ----
def test_owner_lists_users_without_password_material(api_owner):
    r = api_owner.get("/api/users")
    assert r.status_code == 200
    rows = r.json()
    assert {u["username"] for u in rows} == {"owner", "asst"}
    assert all(set(u) == {"id", "username", "role", "active", "created_at"} for u in rows)
    assert "scrypt" not in r.text and "password" not in r.text


def test_create_assistant_can_log_in_and_is_audited(api_app, api_owner):
    r = api_owner.post("/api/users", json={"username": "helper", "password": "helperpass1", "role": "assistant"})
    assert r.status_code == 201 and r.json()["username"] == "helper" and r.json()["role"] == "assistant"
    assert "password" not in r.text and "scrypt" not in r.text
    api_login(api_app, "helper", "helperpass1")
    (action, entity_id, before, after), = audits(api_app)
    assert action == "create" and entity_id == r.json()["id"] and before is None
    assert after == {"username": "helper", "role": "assistant", "active": True}
    with api_app.state.session_factory() as s:
        assert verify_password("helperpass1", s.query(User).filter_by(username="helper").one().password_hash)


@pytest.mark.parametrize("body,code", [
    ({"username": "ab", "password": "longenough1", "role": "assistant"}, 422),
    ({"username": "x" * 65, "password": "longenough1", "role": "assistant"}, 422),
    ({"username": "   ", "password": "longenough1", "role": "assistant"}, 422),
    ({"username": "helper", "password": "short", "role": "assistant"}, 422),
    ({"username": "helper", "password": "longenough1", "role": "owner"}, 422),
    ({"username": "helper", "password": "longenough1", "role": "admin"}, 422),
    ({"username": "asst", "password": "longenough1", "role": "assistant"}, 409),
    ({"username": "ASST", "password": "longenough1", "role": "assistant"}, 409),
])
def test_create_user_rejections(api_app, api_owner, body, code):
    assert api_owner.post("/api/users", json=body).status_code == code
    assert {u["username"] for u in api_owner.get("/api/users").json()} == {"owner", "asst"}
    assert audits(api_app) == []


def test_username_boundaries_ok(api_owner):
    assert api_owner.post("/api/users", json={"username": "abc", "password": "12345678", "role": "assistant"}).status_code == 201
    assert api_owner.post("/api/users", json={"username": "y" * 64, "password": "12345678", "role": "assistant"}).status_code == 201


def test_assistant_forbidden_on_all_user_routes(api_asst, api_owner):
    calls = [api_asst.get("/api/users"),
             api_asst.post("/api/users", json={"username": "helper", "password": "helperpass1", "role": "assistant"}),
             api_asst.patch(f"/api/users/{uid(api_owner, 'owner')}", json={"active": False}),
             api_asst.patch(f"/api/users/{uid(api_owner, 'asst')}", json={"password": "newpassword1"})]
    assert [r.status_code for r in calls] == [403] * 4
    assert {u["username"] for u in api_owner.get("/api/users").json()} == {"owner", "asst"}
    assert all(u["active"] for u in api_owner.get("/api/users").json())


# ---- activate / deactivate ----
def test_deactivated_session_stops_at_next_request(api_app, api_owner, api_asst):
    assert api_asst.get("/api/jobs").status_code == 200
    r = api_owner.patch(f"/api/users/{uid(api_owner, 'asst')}", json={"active": False})
    assert r.status_code == 200 and r.json()["active"] is False
    assert api_asst.get("/api/me").status_code == 401 and api_asst.get("/api/jobs").status_code == 401
    assert TestClient(api_app).post("/api/login", json={"username": "asst", "password": "asstpass12"}).status_code == 401
    assert api_owner.patch(f"/api/users/{uid(api_owner, 'asst')}", json={"active": True}).json()["active"] is True
    api_login(api_app, "asst", "asstpass12")
    assert [a[0] for a in audits(api_app)] == ["deactivate", "activate"]


def test_cannot_deactivate_self(api_app, api_owner):
    r = api_owner.patch(f"/api/users/{uid(api_owner, 'owner')}", json={"active": False})
    assert r.status_code == 422
    assert api_owner.get("/api/me").status_code == 200 and audits(api_app) == []


def test_service_refuses_deactivating_last_active_owner(session, user):
    helper = User(username="helper", password_hash="x", role="assistant")
    session.add(helper)
    session.flush()
    with pytest.raises(ValueError):      # the acting user is not the owner, but the last active owner is protected
        users_svc.set_active(session, helper, user.id, False)
    assert user.active is True
    session.add(User(username="owner2", password_hash="x", role="owner"))
    session.flush()
    users_svc.set_active(session, helper, user.id, False)   # allowed now: owner2 remains
    assert user.active is False


def test_patch_unknown_user_404_and_empty_422(api_owner):
    assert api_owner.patch("/api/users/999", json={"active": False}).status_code == 404
    assert api_owner.patch(f"/api/users/{uid(api_owner, 'asst')}", json={}).status_code == 422


# ---- owner resets a password ----
def test_owner_resets_assistant_password(api_app, api_owner):
    r = api_owner.patch(f"/api/users/{uid(api_owner, 'asst')}", json={"password": "brandnewpass1"})
    assert r.status_code == 200 and "brandnew" not in r.text and "scrypt" not in r.text
    assert TestClient(api_app).post("/api/login", json={"username": "asst", "password": "asstpass12"}).status_code == 401
    api_login(api_app, "asst", "brandnewpass1")
    assert api_owner.patch(f"/api/users/{uid(api_owner, 'asst')}", json={"password": "short"}).status_code == 422
    rows = audits(api_app)
    assert [a[0] for a in rows] == ["set_password"] and rows[0][2] is None and rows[0][3] is None
    assert "brandnew" not in repr(rows) and "scrypt" not in repr(rows)


# ---- own password ----
def test_change_own_password(api_app, api_asst):
    r = api_asst.post("/api/me/password", json={"current": "asstpass12", "new": "freshpass123"})
    assert r.status_code == 200 and r.json() == {"ok": True}
    anon = TestClient(api_app)
    assert anon.post("/api/login", json={"username": "asst", "password": "asstpass12"}).status_code == 401
    assert anon.post("/api/login", json={"username": "asst", "password": "freshpass123"}).status_code == 200
    with api_app.state.session_factory() as s:
        asst_id = s.query(User).filter_by(username="asst").one().id
    assert audits(api_app) == [("change_password", asst_id, None, None)]


def test_change_own_password_rejections(api_app, api_asst):
    assert api_asst.post("/api/me/password", json={"current": "wrongwrong1", "new": "freshpass123"}).status_code == 422
    assert api_asst.post("/api/me/password", json={"current": "asstpass12", "new": "short"}).status_code == 422
    assert TestClient(api_app).post("/api/login", json={"username": "asst", "password": "asstpass12"}).status_code == 200
    assert audits(api_app) == []
    assert TestClient(api_app).post("/api/me/password", json={"current": "a", "new": "b" * 8}).status_code == 401


def test_password_material_never_in_logs(api_owner, caplog):
    with caplog.at_level("DEBUG"):
        api_owner.post("/api/users", json={"username": "helper", "password": "secretvalue99", "role": "assistant"})
        api_owner.post("/api/me/password", json={"current": "ownerpass1", "new": "secretvalue98"})
    assert "secretvalue" not in caplog.text
