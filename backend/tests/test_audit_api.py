"""Audit viewer (GET /audit, owner only) and the guarantee that no audit row carries password material."""
import json
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from rinaaz.models import AuditLog, User

JOB = dict(customer_name="Test Customer A", order_date="2026-10-21", width_in=12, height_in=48, thickness_mm=2,
           pieces=2, weight_kg=10, price_per_kg=145, sheet_cost_per_kg=70, scrap_per_kg=33, density=7.9)


def seed(app):
    """Seven hand-made rows (ids 1..7, in that order) with known timestamps, users and entities."""
    with app.state.session_factory() as s:
        owner = s.query(User).filter_by(username="owner").one().id
        asst = s.query(User).filter_by(username="asst").one().id
        rows = [
            (datetime(2026, 10, 1, 9), owner, "job", 1, "create", None, {"weight_kg": 10, "notes": None}),
            (datetime(2026, 10, 2, 0, 0, 0), asst, "job", 1, "update", {"weight_kg": 10, "pieces": 2},
             {"weight_kg": 12, "pieces": 2}),
            (datetime(2026, 10, 2, 23, 59, 59), owner, "payment", 5, "create", None, {"amount_paise": 500}),
            (datetime(2026, 10, 3, 0, 0, 0), owner, "payment", 5, "void", {"amount_paise": 500, "voided": False},
             {"amount_paise": 500, "voided": True}),
            (datetime(2026, 10, 4, 12), None, "setting", 0, "update", {"density": "8.2"}, {"density": "7.9"}),
            (datetime(2026, 10, 5, 12), asst, "customer", 3, "update", {"phone": None}, {"phone": "000"}),
            (datetime(2026, 10, 6, 12), owner, "job", 2, "delete", {"weight_kg": 4, "deleted": False},
             {"weight_kg": 4, "deleted": True}),
        ]
        for at, uid, entity, eid, action, before, after in rows:
            s.add(AuditLog(at=at, user_id=uid, entity=entity, entity_id=eid, action=action, before=before, after=after))
        s.commit()
        return owner, asst


@pytest.fixture(autouse=True)
def utc_server(monkeypatch):
    """start/end are server-local dates (D: audit local days); the fixed-clock seed below assumes a UTC server."""
    monkeypatch.setattr("rinaaz.audit_view._local_tz", lambda: timezone.utc)


@pytest.fixture()
def seeded(api_app, api_owner):
    owner, asst = seed(api_app)
    return api_app, owner, asst


def ids(r):
    assert r.status_code == 200, r.text
    return [i["id"] for i in r.json()["items"]]


def test_newest_first_with_total_and_item_shape(seeded, api_owner):
    r = api_owner.get("/api/audit")
    body = r.json()
    assert set(body) == {"items", "total"} and body["total"] == 7
    assert ids(r) == [7, 6, 5, 4, 3, 2, 1]
    assert set(body["items"][0]) == {"id", "at", "user", "entity", "entity_id", "action", "before", "after", "changes"}
    assert body["items"][0]["user"] == "owner" and body["items"][2]["user"] is None and body["items"][1]["user"] == "asst"
    assert body["items"][0]["at"].startswith("2026-10-06T12:00:00")


@pytest.mark.parametrize("params,expected", [
    ({"entity": "job"}, [7, 2, 1]),
    ({"entity": "job", "entity_id": 1}, [2, 1]),
    ({"entity_id": 5}, [4, 3]),
    ({"action": "update"}, [6, 5, 2]),
    ({"entity": "payment", "action": "void"}, [4]),
    ({"entity": "nothing"}, []),
    ({"start": "2026-10-02"}, [7, 6, 5, 4, 3, 2]),          # start is inclusive: 00:00:00 on the day counts
    ({"end": "2026-10-03"}, [3, 2, 1]),                      # end is exclusive: 00:00:00 on the day is out
    ({"start": "2026-10-02", "end": "2026-10-03"}, [3, 2]),
    ({"start": "2026-10-05", "end": "2026-10-05"}, []),
    ({"start": "2026-10-06", "end": "2026-10-07"}, [7]),
])
def test_filters(seeded, api_owner, params, expected):
    r = api_owner.get("/api/audit", params=params)
    assert ids(r) == expected and r.json()["total"] == len(expected)


def test_user_filter(seeded, api_owner):
    _, owner, asst = seeded
    assert ids(api_owner.get("/api/audit", params={"user_id": asst})) == [6, 2]
    assert ids(api_owner.get("/api/audit", params={"user_id": owner, "entity": "job"})) == [7, 1]


def test_paging_keeps_total_of_the_whole_filtered_set(seeded, api_owner):
    r = api_owner.get("/api/audit", params={"limit": 3, "offset": 2})
    assert ids(r) == [5, 4, 3] and r.json()["total"] == 7
    assert ids(api_owner.get("/api/audit", params={"limit": 3, "offset": 6})) == [1]
    assert ids(api_owner.get("/api/audit", params={"limit": 3, "offset": 50})) == []
    one = api_owner.get("/api/audit", params={"entity": "job", "limit": 1})
    assert ids(one) == [7] and one.json()["total"] == 3
    assert len(api_owner.get("/api/audit").json()["items"]) == 7        # default limit 50


@pytest.mark.parametrize("params", [{"limit": 0}, {"limit": 1001}, {"limit": "x"}, {"offset": -1}, {"start": "yesterday"},
                                    {"end": "2026-13-45"}, {"user_id": "me"}])
def test_bad_parameters_are_422(api_owner, params):
    assert api_owner.get("/api/audit", params=params).status_code == 422


def test_limit_1000_is_accepted(api_owner):
    assert api_owner.get("/api/audit", params={"limit": 1000}).status_code == 200


def by_id(r):
    return {i["id"]: i for i in r.json()["items"]}


def test_changes_lists_only_differing_fields(seeded, api_owner):
    items = by_id(api_owner.get("/api/audit"))
    assert items[2]["changes"] == [{"field": "weight_kg", "before": 10, "after": 12}]     # pieces unchanged: left out
    assert items[7]["changes"] == [{"field": "deleted", "before": False, "after": True}]  # weight unchanged
    assert items[4]["changes"] == [{"field": "voided", "before": False, "after": True}]
    assert items[6]["changes"] == [{"field": "phone", "before": None, "after": "000"}]


def test_changes_for_create_lists_every_after_field(seeded, api_owner):
    items = by_id(api_owner.get("/api/audit"))
    assert items[1]["before"] is None
    assert items[1]["changes"] == [{"field": "weight_kg", "before": None, "after": 10},
                                   {"field": "notes", "before": None, "after": None}]
    assert items[3]["changes"] == [{"field": "amount_paise", "before": None, "after": 500}]


def test_row_with_no_snapshots_has_empty_changes(api_app, api_owner):
    with api_app.state.session_factory() as s:
        s.add(AuditLog(at=datetime(2026, 10, 1), user_id=None, entity="user", entity_id=9, action="set_password"))
        s.commit()
    item = api_owner.get("/api/audit").json()["items"][-1]
    assert item["changes"] == [] and item["before"] is None and item["after"] is None


def test_job_update_through_the_api_shows_its_changes(api_owner):
    job = api_owner.post("/api/jobs", json=JOB).json()
    assert api_owner.patch(f"/api/jobs/{job['id']}", json={"weight_kg": 9.5}).status_code == 200
    r = api_owner.get("/api/audit", params={"entity": "job", "entity_id": job["id"], "action": "update"})
    (item,) = r.json()["items"]
    fields = {c["field"]: c for c in item["changes"]}
    assert float(fields["weight_kg"]["before"]) == 10 and float(fields["weight_kg"]["after"]) == 9.5   # snapshots hold decimals as text
    assert "price_per_kg" not in fields and "customer_id" not in fields
    created = api_owner.get("/api/audit", params={"entity": "job", "action": "create"}).json()["items"][0]
    assert created["user"] == "owner" and {c["field"] for c in created["changes"]} == set(created["after"])


# ---- authorization ----
def test_audit_is_owner_only(api_app, api_asst):
    r = api_asst.get("/api/audit")
    assert r.status_code == 403 and set(r.json()) == {"detail"}
    assert TestClient(api_app).get("/api/audit").status_code == 401


# ---- no password material in the audit log ----
def test_audit_rows_never_contain_password_material(api_app, api_owner):
    r = api_owner.post("/api/users", json={"username": "helper", "password": "helperpass1", "role": "assistant"})
    helper = r.json()["id"]
    asst = next(u["id"] for u in api_owner.get("/api/users").json() if u["username"] == "asst")
    api_owner.patch(f"/api/users/{helper}", json={"password": "resetpass99"})
    api_owner.patch(f"/api/users/{asst}", json={"active": False})
    api_owner.patch(f"/api/users/{asst}", json={"active": True})
    api_owner.post("/api/me/password", json={"current": "ownerpass1", "new": "newownerpass2"})
    api_owner.put("/api/settings", json={"business": {"name": "Test Works"}})
    users = api_owner.get("/api/audit", params={"entity": "user", "limit": 1000}).json()
    assert {i["action"] for i in users["items"]} >= {"create", "set_password", "deactivate", "activate", "change_password"}
    with api_app.state.session_factory() as s:
        rows = [(a.before, a.after) for a in s.query(AuditLog)]
    # action names ("set_password") are labels; the snapshots and changes must hold nothing of the kind
    for blob in (json.dumps(rows), json.dumps([(i["before"], i["after"], i["changes"]) for i in users["items"]])):
        low = blob.lower()
        assert "password" not in low and "hash" not in low and "scrypt" not in low
        for secret in ("helperpass1", "resetpass99", "newownerpass2", "ownerpass1"):
            assert secret not in blob


def add_row(app, at):
    with app.state.session_factory() as s:
        row = AuditLog(at=at, user_id=None, entity="job", entity_id=99, action="create", before=None, after={"x": 1})
        s.add(row)
        s.commit()
        return row.id


@pytest.mark.parametrize("offset_hours,minutes", [(5, 30), (-5, 0)])
def test_start_end_are_server_local_days(api_app, api_owner, monkeypatch, offset_hours, minutes):
    tz = timezone(timedelta(hours=offset_hours, minutes=minutes if offset_hours > 0 else 0))
    monkeypatch.setattr("rinaaz.audit_view._local_tz", lambda: tz)
    # 2026-10-01 20:00 UTC is 01:30 on Oct 2 at +05:30, but 15:00 on Oct 1 at -05:00
    row = add_row(api_app, datetime(2026, 10, 1, 20, 0))
    local = (datetime(2026, 10, 1, 20, 0, tzinfo=timezone.utc).astimezone(tz)).date().isoformat()
    other = "2026-10-01" if local == "2026-10-02" else "2026-10-02"
    assert local == ("2026-10-02" if offset_hours > 0 else "2026-10-01")
    hit = api_owner.get("/api/audit", params={"start": local, "end": (datetime.fromisoformat(local) + timedelta(days=1)).date().isoformat()})
    assert ids(hit) == [row]
    miss = api_owner.get("/api/audit", params={"start": other, "end": (datetime.fromisoformat(other) + timedelta(days=1)).date().isoformat()})
    assert ids(miss) == []


def test_local_day_start_is_inclusive_and_end_exclusive_in_local_time(api_app, api_owner, monkeypatch):
    monkeypatch.setattr("rinaaz.audit_view._local_tz", lambda: timezone(timedelta(hours=5, minutes=30)))
    before = add_row(api_app, datetime(2026, 10, 1, 18, 29, 59))     # 23:59:59 on Oct 1 local
    first = add_row(api_app, datetime(2026, 10, 1, 18, 30, 0))       # 00:00:00 on Oct 2 local
    last = add_row(api_app, datetime(2026, 10, 2, 18, 29, 59))       # 23:59:59 on Oct 2 local
    after = add_row(api_app, datetime(2026, 10, 2, 18, 30, 0))       # 00:00:00 on Oct 3 local
    got = ids(api_owner.get("/api/audit", params={"start": "2026-10-02", "end": "2026-10-03"}))
    assert got == [last, first]
    assert before not in got and after not in got


def test_server_local_timezone_is_the_default(monkeypatch):
    from rinaaz import audit_view
    monkeypatch.undo()
    assert audit_view._local_tz().utcoffset(None) == datetime.now().astimezone().utcoffset()
