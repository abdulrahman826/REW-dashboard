"""Session lifetime (absolute, D-13), credential-version revocation and the login/me response shape."""
from datetime import datetime, timezone

from rinaaz.db import SCHEMA_VERSION

from fastapi.testclient import TestClient
from sqlalchemy import inspect

from conftest import FakeClock, build_app

HOURS = 2


def iso(epoch):
    return datetime.fromtimestamp(epoch, timezone.utc).replace(microsecond=0)


def parse(text):
    return datetime.fromisoformat(text.replace("Z", "+00:00"))


def login(app, name="asst", password="asstpass12"):
    c = TestClient(app)
    r = c.post("/api/login", json={"username": name, "password": password})
    assert r.status_code == 200
    return c, r


def uid(c, name):
    return next(u["id"] for u in c.get("/api/users").json() if u["username"] == name)


def test_login_and_me_return_id_and_expiry(tmp_path):
    clock = FakeClock()
    c, r = login(build_app(tmp_path, session_hours=HOURS, clock=clock))
    me = c.get("/api/me").json()
    assert set(r.json()) == set(me) == {"id", "username", "role", "expires_at"}
    assert r.json()["username"] == "asst" and r.json()["role"] == "assistant" and isinstance(r.json()["id"], int)
    assert parse(r.json()["expires_at"]) == iso(clock.now + HOURS * 3600) == parse(me["expires_at"])


def test_session_valid_just_before_expiry_and_401_just_after(tmp_path):
    clock = FakeClock()
    c, _ = login(build_app(tmp_path, session_hours=HOURS, clock=clock))
    clock.now += HOURS * 3600 - 1
    assert c.get("/api/me").status_code == 200
    clock.now += 2
    r = c.get("/api/me")
    assert r.status_code == 401 and c.get("/api/jobs").status_code == 401


def test_expiry_is_absolute_activity_does_not_extend_it(tmp_path):
    clock = FakeClock()
    c, r = login(build_app(tmp_path, session_hours=HOURS, clock=clock))
    for _ in range(3):
        clock.now += HOURS * 3600 / 3 - 1
        assert c.get("/api/me").status_code == 200
    assert parse(c.get("/api/me").json()["expires_at"]) == parse(r.json()["expires_at"])
    clock.now += 60
    assert c.get("/api/me").status_code == 401


def test_logging_in_again_after_expiry_starts_a_fresh_session(tmp_path):
    clock = FakeClock()
    app = build_app(tmp_path, session_hours=HOURS, clock=clock)
    c, _ = login(app)
    clock.now += HOURS * 3600 + 5
    assert c.get("/api/me").status_code == 401
    assert c.post("/api/login", json={"username": "asst", "password": "asstpass12"}).status_code == 200
    assert c.get("/api/me").status_code == 200


def test_cookie_max_age_follows_session_hours(tmp_path):
    (tmp_path / "a").mkdir()
    (tmp_path / "b").mkdir()
    _, r = login(build_app(tmp_path / "a", session_hours=HOURS))
    assert f"Max-Age={HOURS * 3600}" in r.headers["set-cookie"]
    _, r = login(build_app(tmp_path / "b"))
    assert "Max-Age=43200" in r.headers["set-cookie"]


def test_settings_still_reports_session_hours(tmp_path):
    c, _ = login(build_app(tmp_path, session_hours=HOURS), "owner", "ownerpass1")
    assert c.get("/api/settings").json()["session_hours"] == HOURS


def test_deactivated_users_cookie_dies(api_app):
    asst, _ = login(api_app)
    owner, _ = login(api_app, "owner", "ownerpass1")
    assert owner.patch(f"/api/users/{uid(owner, 'asst')}", json={"active": False}).status_code == 200
    assert asst.get("/api/me").status_code == 401


def test_own_password_change_kills_other_sessions_but_not_this_one(api_app):
    here, _ = login(api_app)
    elsewhere, _ = login(api_app)
    r = here.post("/api/me/password", json={"current": "asstpass12", "new": "freshpass123"})
    assert r.status_code == 200
    assert here.get("/api/me").status_code == 200       # still logged in
    assert elsewhere.get("/api/me").status_code == 401  # the other session is revoked
    assert elsewhere.get("/api/jobs").status_code == 401
    here.post("/api/me/password", json={"current": "freshpass123", "new": "another-pass9"})
    assert here.get("/api/me").status_code == 200       # and again


def test_failed_password_change_revokes_nothing(api_app):
    here, _ = login(api_app)
    elsewhere, _ = login(api_app)
    assert here.post("/api/me/password", json={"current": "wrongwrong1", "new": "freshpass123"}).status_code == 422
    assert here.post("/api/me/password", json={"current": "asstpass12", "new": "short"}).status_code == 422
    assert here.get("/api/me").status_code == 200 and elsewhere.get("/api/me").status_code == 200


def test_owner_reset_kills_that_users_sessions(api_app):
    asst, _ = login(api_app)
    owner, _ = login(api_app, "owner", "ownerpass1")
    assert owner.patch(f"/api/users/{uid(owner, 'asst')}", json={"password": "brandnewpass1"}).status_code == 200
    assert asst.get("/api/me").status_code == 401
    assert owner.get("/api/me").status_code == 200       # other users are unaffected
    login(api_app, "asst", "brandnewpass1")


def test_owner_resetting_own_password_keeps_this_session_only(api_app):
    here, _ = login(api_app, "owner", "ownerpass1")
    elsewhere, _ = login(api_app, "owner", "ownerpass1")
    assert here.patch(f"/api/users/{uid(here, 'owner')}", json={"password": "brandnewpass1"}).status_code == 200
    assert here.get("/api/me").status_code == 200 and elsewhere.get("/api/me").status_code == 401


def test_reactivated_user_must_log_in_again(api_app):
    asst, _ = login(api_app)
    owner, _ = login(api_app, "owner", "ownerpass1")
    owner.patch(f"/api/users/{uid(owner, 'asst')}", json={"active": False})
    owner.patch(f"/api/users/{uid(owner, 'asst')}", json={"active": True})
    assert asst.get("/api/me").status_code == 401        # the old cookie stays dead after reactivation
    login(api_app)


def test_schema_has_credential_version_and_stays_v5(api_app):
    cols = {c["name"]: c for c in inspect(api_app.state.engine).get_columns("users")}
    assert "credential_version" in cols and cols["credential_version"]["nullable"] is False
    assert TestClient(api_app).get("/api/health").json()["schema_version"] == SCHEMA_VERSION


def test_cookie_without_session_markers_is_rejected(api_app):
    """A cookie that only has `uid` (the old format) is no longer a session."""
    from itsdangerous import TimestampSigner
    import base64, json
    payload = base64.b64encode(json.dumps({"uid": 1}).encode())
    cookie = TimestampSigner("test-secret-test-secret").sign(payload).decode()
    c = TestClient(api_app)
    c.cookies.set("session", cookie)
    assert c.get("/api/me").status_code == 401
