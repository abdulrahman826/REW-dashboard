"""Scrap sales (D-1): realized scrap revenue. Owner only, audited, soft-voided with a reason."""
from datetime import date
from decimal import Decimal

import pytest
from sqlalchemy import select

from rinaaz import scrap, services as svc
from rinaaz.models import AuditLog, ScrapSale

SALE = {"sold_on": "2026-10-18", "weight_kg": 1.5, "amount_rupees": 90, "buyer": "Test Buyer", "note": "mixed offcuts"}


def sale(session, user, day=date(2026, 10, 18), kg="1.5", rupees=90, **kw):
    return scrap.record_sale(session, user, sold_on=day, weight_kg=Decimal(kg), amount_rupees=rupees, **kw)


# ---------------- service ----------------
def test_record_stores_paise_and_audits(session, user):
    s = sale(session, user, buyer="Test Buyer", note="offcuts")
    assert (s.sold_on, s.weight_kg, s.amount_paise, s.buyer, s.note) == (date(2026, 10, 18), Decimal("1.5"), 9000,
                                                                          "Test Buyer", "offcuts")
    log = session.scalars(select(AuditLog).where(AuditLog.entity == "scrap_sale")).one()
    assert (log.action, log.entity_id, log.user_id) == ("create", s.id, user.id)
    assert log.after["amount_paise"] == 9000 and log.after["weight_kg"] == "1.5" and log.after["sold_on"] == "2026-10-18"


@pytest.mark.parametrize("kg,rupees", [("0", 90), ("-1", 90), ("1", 0), ("1", -5), ("NaN", 90), ("Infinity", 90)])
def test_record_rejects_invalid_and_writes_nothing(session, user, kg, rupees):
    with pytest.raises(ValueError):
        sale(session, user, kg=kg, rupees=rupees)
    assert session.query(ScrapSale).count() == 0 and session.query(AuditLog).count() == 0


@pytest.mark.parametrize("rupees", [90.5, "90", True, None])
def test_record_requires_whole_rupees(session, user, rupees):
    with pytest.raises(ValueError):
        sale(session, user, rupees=rupees)
    assert session.query(ScrapSale).count() == 0


def test_void_needs_reason_and_is_soft_audited_and_once_only(session, user):
    s = sale(session, user)
    for bad in ("", "   ", None):
        with pytest.raises(ValueError):
            scrap.void_sale(session, user, s.id, bad)
    assert s.voided_at is None
    scrap.void_sale(session, user, s.id, "  wrong weight ")
    assert s.voided_at is not None and s.void_reason == "wrong weight" and s.voided_by == user.id
    assert session.query(ScrapSale).count() == 1                     # kept, not deleted
    with pytest.raises(ValueError, match="already voided"):
        scrap.void_sale(session, user, s.id, "again")
    actions = [a.action for a in session.scalars(select(AuditLog).where(AuditLog.entity == "scrap_sale").order_by(AuditLog.id))]
    assert actions == ["create", "void"]
    with pytest.raises(svc.NotFound):
        scrap.void_sale(session, user, 999, "x")


def test_list_range_end_exclusive_totals_skip_voided(session, user):
    a = sale(session, user, date(2026, 10, 1), "1.5", 90)
    sale(session, user, date(2026, 10, 31), "0.5", 40)
    sale(session, user, date(2026, 11, 1), "2", 150)                  # end is exclusive
    sale(session, user, date(2026, 9, 30), "0.25", 20)                # before start
    v = sale(session, user, date(2026, 10, 20), "3", 300)
    scrap.void_sale(session, user, v.id, "typo")
    rows, total, kg, paise = scrap.list_sales(session, start=date(2026, 10, 1), end=date(2026, 11, 1))
    assert [r.sold_on for r in rows] == [date(2026, 10, 31), date(2026, 10, 1)]      # newest first, voided hidden
    assert (total, kg, paise) == (2, Decimal("2.0"), 13000)                          # 1.5 + 0.5 kg; 9000 + 4000 paise
    rows, total, kg, paise = scrap.list_sales(session, start=date(2026, 10, 1), end=date(2026, 11, 1), include_voided=True)
    assert (total, len(rows), kg, paise) == (3, 3, Decimal("2.0"), 13000)           # voided listed, never totalled
    assert a.id in {r.id for r in rows}
    rows, total, kg, paise = scrap.list_sales(session, start=date(2026, 10, 1), end=date(2026, 11, 1), limit=1, offset=1)
    assert [r.sold_on for r in rows] == [date(2026, 10, 1)] and total == 2 and paise == 13000   # totals cover all pages
    assert scrap.list_sales(session)[1:] == (4, Decimal("4.25"), 9000 + 4000 + 15000 + 2000)    # no range = everything live


def test_empty_list_totals_are_zero(session):
    assert scrap.list_sales(session) == ([], 0, Decimal(0), 0)


# ---------------- API ----------------
def test_api_create_list_void_roundtrip(api_owner):
    r = api_owner.post("/api/scrap-sales", json=SALE)
    assert r.status_code == 201, r.text
    made = r.json()
    assert made == {"id": made["id"], "sold_on": "2026-10-18", "weight_kg": 1.5, "amount_paise": 9000,
                    "buyer": "Test Buyer", "note": "mixed offcuts", "voided": False, "void_reason": None}
    api_owner.post("/api/scrap-sales", json={**SALE, "sold_on": "2026-10-20", "weight_kg": 0.5, "amount_rupees": 40})
    listed = api_owner.get("/api/scrap-sales", params={"start": "2026-10-01", "end": "2026-11-01"}).json()
    assert [i["sold_on"] for i in listed["items"]] == ["2026-10-20", "2026-10-18"]
    assert (listed["total"], listed["total_weight_kg"], listed["total_amount_paise"]) == (2, 2.0, 13000)
    v = api_owner.post(f"/api/scrap-sales/{made['id']}/void", json={"reason": "duplicate entry"})
    assert v.status_code == 200 and v.json()["voided"] is True and v.json()["void_reason"] == "duplicate entry"
    listed = api_owner.get("/api/scrap-sales").json()
    assert (listed["total"], listed["total_weight_kg"], listed["total_amount_paise"]) == (1, 0.5, 4000)
    both = api_owner.get("/api/scrap-sales", params={"include_voided": True}).json()
    assert both["total"] == 2 and [i["voided"] for i in both["items"]] == [False, True]
    assert (both["total_weight_kg"], both["total_amount_paise"]) == (0.5, 4000)


def test_api_validation_and_errors(api_owner):
    for bad in ({"weight_kg": 0}, {"weight_kg": -1}, {"amount_rupees": 0}, {"amount_rupees": 90.5},
                {"amount_rupees": -3}, {"sold_on": "not-a-date"}, {"buyer": "x" * 121}):
        assert api_owner.post("/api/scrap-sales", json={**SALE, **bad}).status_code == 422, bad
    missing = {k: v for k, v in SALE.items() if k != "sold_on"}
    assert api_owner.post("/api/scrap-sales", json=missing).status_code == 422
    assert api_owner.get("/api/scrap-sales").json()["total"] == 0
    minimal = api_owner.post("/api/scrap-sales", json={"sold_on": "2026-10-18", "weight_kg": 2, "amount_rupees": 1})
    assert minimal.status_code == 201 and minimal.json()["buyer"] is None and minimal.json()["amount_paise"] == 100
    sid = minimal.json()["id"]
    assert api_owner.post(f"/api/scrap-sales/{sid}/void", json={}).status_code == 422
    assert api_owner.post(f"/api/scrap-sales/{sid}/void", json={"reason": "   "}).status_code == 422
    assert api_owner.post("/api/scrap-sales/999/void", json={"reason": "x"}).status_code == 404
    assert api_owner.post(f"/api/scrap-sales/{sid}/void", json={"reason": "x"}).status_code == 200
    assert api_owner.post(f"/api/scrap-sales/{sid}/void", json={"reason": "x"}).status_code == 422     # double void
    assert api_owner.get("/api/scrap-sales", params={"limit": 0}).status_code == 422


def test_api_assistant_and_anonymous_are_refused_and_nothing_changes(api_app, api_owner, api_asst):
    from fastapi.testclient import TestClient

    sid = api_owner.post("/api/scrap-sales", json=SALE).json()["id"]
    anon = TestClient(api_app)
    for client, code in ((api_asst, 403), (anon, 401)):
        assert client.post("/api/scrap-sales", json=SALE).status_code == code
        assert client.get("/api/scrap-sales").status_code == code
        assert client.post(f"/api/scrap-sales/{sid}/void", json={"reason": "x"}).status_code == code
    body = api_asst.get("/api/scrap-sales").json()
    assert set(body) == {"detail"}
    listed = api_owner.get("/api/scrap-sales").json()
    assert listed["total"] == 1 and listed["items"][0]["voided"] is False


def test_api_actions_are_audited_under_scrap_sale(api_owner, api_app):
    sid = api_owner.post("/api/scrap-sales", json=SALE).json()["id"]
    api_owner.post(f"/api/scrap-sales/{sid}/void", json={"reason": "oops"})
    with api_app.state.session_factory() as s:
        rows = s.scalars(select(AuditLog).where(AuditLog.entity == "scrap_sale").order_by(AuditLog.id)).all()
        assert [(r.entity_id, r.action) for r in rows] == [(sid, "create"), (sid, "void")]
        assert rows[1].before["void_reason"] is None and rows[1].after["void_reason"] == "oops"
