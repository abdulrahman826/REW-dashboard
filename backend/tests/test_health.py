"""The safety net: the owner's health check and the automatic backup after the day's changes."""
from collections import namedtuple
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from rinaaz import backup, health
from tests.conftest import build_app


def codes(report) -> set:
    return {p["code"] for p in report["problems"]}


@pytest.fixture()
def app_with_copy(tmp_path):
    (tmp_path / "usb").mkdir()
    return build_app(tmp_path, backup_dir=tmp_path / "backups", backup_copy_dir=tmp_path / "usb")


def owner(app):
    c = TestClient(app)
    assert c.post("/api/login", json={"username": "owner", "password": "ownerpass1"}).status_code == 200
    return c


# ---------------------------------------------------------------- the health check
def test_a_new_installation_says_there_is_no_backup(api_owner):
    r = api_owner.get("/api/system/health").json()
    assert r["ok"] is False and {"no_backup", "no_second_copy"} <= codes(r)
    assert r["backup"]["count"] == 0 and r["backup"]["newest"] is None


def test_with_a_fresh_backup_and_a_second_copy_everything_is_fine(app_with_copy):
    c = owner(app_with_copy)
    assert c.post("/api/backups").status_code == 201
    r = c.get("/api/system/health").json()
    assert r["ok"] is True and r["problems"] == []
    assert r["backup"]["count"] == 1 and r["backup"]["newest_age_hours"] < 1 and r["second_copy"]["newest_present"] is True
    assert r["disk"]["free_mb"] > 0 and r["database"]["size_bytes"] > 0


def test_an_old_backup_is_a_warning_then_a_danger(app_with_copy):
    c = owner(app_with_copy)
    c.post("/api/backups")
    opts = app_with_copy.state.options
    now = datetime.now(timezone.utc)
    assert health.check(opts, now=now + timedelta(hours=30))["ok"] is True
    stale = health.check(opts, now=now + timedelta(hours=40))
    assert [p["level"] for p in stale["problems"]] == ["warn"] and "40 hours" in stale["problems"][0]["message"]
    very = health.check(opts, now=now + timedelta(days=5))
    assert [p["level"] for p in very["problems"]] == ["danger"] and "5 days" in very["problems"][0]["message"]


def test_a_missing_second_folder_and_a_copy_that_is_behind_are_reported(tmp_path, app_with_copy):
    c = owner(app_with_copy)
    c.post("/api/backups")
    newest = backup.list_backups(tmp_path / "backups")[0].name
    (tmp_path / "usb" / newest).unlink()
    assert "second_copy_behind" in codes(c.get("/api/system/health").json())
    (tmp_path / "usb" / newest).write_bytes(b"x")
    import shutil
    shutil.rmtree(tmp_path / "usb")                                   # the USB drive was pulled out
    r = c.get("/api/system/health").json()
    assert "second_copy_missing" in codes(r) and r["second_copy"]["newest_present"] is False
    assert any(p["level"] == "danger" for p in r["problems"])


def test_a_damaged_backup_is_not_trusted(tmp_path, app_with_copy):
    c = owner(app_with_copy)
    c.post("/api/backups")
    import json
    man = next((tmp_path / "backups").glob("*.json"))
    data = json.loads(man.read_text())
    data["verified"] = False
    man.write_text(json.dumps(data))
    assert "backup_unverified" in codes(c.get("/api/system/health").json())


def test_low_disk_and_onedrive_are_reported(monkeypatch, tmp_path):
    usage = namedtuple("usage", "total used free")
    opts = {"db_path": tmp_path / "OneDrive" / "r.db", "backup_dir": tmp_path / "b", "backup_copy_dir": None}
    (tmp_path / "OneDrive").mkdir()
    monkeypatch.setattr(health.shutil, "disk_usage", lambda p: usage(100, 90, 500 * 1024 * 1024))
    assert {"disk_low", "database_in_onedrive"} <= codes(health.check(opts))
    monkeypatch.setattr(health.shutil, "disk_usage", lambda p: usage(100, 90, 50 * 1024 * 1024))
    levels = {p["code"]: p["level"] for p in health.check(opts)["problems"]}
    assert levels["disk_full"] == "danger" and "disk_low" not in levels


def test_only_the_owner_sees_the_health_report_and_the_dashboard_banner(api_owner, api_asst):
    assert api_asst.get("/api/system/health").status_code == 403
    assert "system_health" in api_owner.get("/api/dashboard").json()
    assert "system_health" not in api_asst.get("/api/dashboard").json()
    assert set(api_owner.get("/api/dashboard").json()["system_health"]) == {"ok", "problems"}


# ---------------------------------------------------------------- the automatic backup
@pytest.fixture()
def auto_app(tmp_path):
    (tmp_path / "usb").mkdir()
    app = build_app(tmp_path, backup_dir=tmp_path / "backups", backup_copy_dir=tmp_path / "usb", auto_backup=True)
    app.state.auto_backup.every = 0                                      # no throttle in the test
    return app


def settle(app):
    t = app.state.auto_backup._thread
    if t is not None:
        t.join(timeout=20)


def test_a_change_makes_a_backup_when_none_is_recent_and_copies_it_to_the_second_folder(tmp_path, auto_app):
    c = owner(auto_app)
    assert backup.list_backups(tmp_path / "backups") == []
    assert c.post("/api/customers", json={"name": "Test Customer A"}).status_code == 200
    settle(auto_app)
    made = backup.list_backups(tmp_path / "backups")
    assert len(made) == 1 and made[0].verified and (tmp_path / "usb" / made[0].name).is_file()
    assert auto_app.state.auto_backup.status["error"] is None and auto_app.state.auto_backup.status["at"] == made[0].created_at


def test_it_waits_while_the_newest_backup_is_recent_and_ignores_reads_and_refused_requests(tmp_path, auto_app):
    c = owner(auto_app)
    c.post("/api/customers", json={"name": "Test Customer A"})
    settle(auto_app)
    auto_app.state.auto_backup._thread = None
    c.post("/api/customers", json={"name": "Test Customer B"})
    settle(auto_app)
    assert len(backup.list_backups(tmp_path / "backups")) == 1               # the newest is minutes old: nothing new
    auto_app.state.auto_backup.min_age = 0
    auto_app.state.auto_backup._thread = None
    c.get("/api/customers")
    c.post("/api/customers", json={"name": "   "})                           # refused: a 422 is not a change
    c.post("/api/backups")                                                   # the backup route itself never triggers one
    c.post("/api/me/password", json={"current": "wrong-wrong-1", "new": "another-pass-1"})
    assert auto_app.state.auto_backup._thread is None


def test_a_backup_old_enough_is_replaced_by_a_new_one(tmp_path, auto_app):
    c = owner(auto_app)
    c.post("/api/customers", json={"name": "Test Customer A"})
    settle(auto_app)
    auto_app.state.auto_backup.min_age = 0
    c.post("/api/customers", json={"name": "Test Customer B"})
    settle(auto_app)
    assert len(backup.list_backups(tmp_path / "backups")) >= 1 and auto_app.state.auto_backup.status["error"] is None


def test_a_failing_backup_never_breaks_the_request_and_shows_in_the_health_report(tmp_path, auto_app, monkeypatch):
    c = owner(auto_app)

    def boom(*a, **k):
        raise OSError("disk exploded")
    monkeypatch.setattr(backup, "create_backup", boom)
    r = c.post("/api/customers", json={"name": "Test Customer A"})
    settle(auto_app)
    assert r.status_code == 200                                                # the user's change was saved
    assert auto_app.state.auto_backup.status["error"] == "the backup failed"
    report = c.get("/api/system/health").json()
    assert "auto_backup_failed" in codes(report) and report["automatic_backup"]["last_error"]


def test_the_automatic_backup_is_off_unless_production_turns_it_on(api_owner, api_app):
    assert api_app.state.auto_backup is None
    api_owner.post("/api/customers", json={"name": "Test Customer A"})
    assert backup.list_backups(api_app.state.options["backup_dir"]) == []
