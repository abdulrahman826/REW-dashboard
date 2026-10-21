from decimal import Decimal

import pytest

from rinaaz import settings_store as ss
from rinaaz.models import AuditLog, Material


def _audits(session):
    return session.query(AuditLog).filter_by(entity="setting").order_by(AuditLog.id).all()


def test_get_default_and_get_all_empty(session):
    assert ss.get(session, "business_name") is None
    assert ss.get(session, "business_name", "x") == "x"
    assert ss.get_all(session) == {}


def test_set_text_and_audit(session, user):
    ss.set(session, user, "business_name", "  Test Works ")
    assert ss.get(session, "business_name") == "Test Works"
    ss.set(session, user, "business_name", "Test Works 2")
    first, second = _audits(session)
    assert first.before == {"business_name": None} and first.after == {"business_name": "Test Works"}
    assert second.before == {"business_name": "Test Works"} and second.after == {"business_name": "Test Works 2"}
    assert second.user_id == user.id and second.action == "update"


def test_unchanged_value_is_not_audited(session, user):
    ss.set(session, user, "quote_footer", "thanks")
    ss.set(session, user, "quote_footer", "thanks")
    assert len(_audits(session)) == 1


def test_numeric_keys_are_decimal(session, user):
    ss.set(session, user, "default_sheet_cost_per_kg", "55.5")
    ss.set(session, user, "default_scrap_per_kg", 30)
    assert ss.get(session, "default_sheet_cost_per_kg") == Decimal("55.5")
    assert ss.get(session, "default_scrap_per_kg") == Decimal("30")
    assert ss.get_all(session) == {"default_sheet_cost_per_kg": Decimal("55.5"), "default_scrap_per_kg": Decimal("30")}


@pytest.mark.parametrize("bad", ["-1", "abc", "", "NaN", "Infinity", None, True])
def test_numeric_validation(session, user, bad):
    with pytest.raises(ValueError):
        ss.set(session, user, "default_scrap_per_kg", bad)
    assert _audits(session) == []


def test_zero_is_allowed(session, user):
    ss.set(session, user, "default_scrap_per_kg", "0")
    assert ss.get(session, "default_scrap_per_kg") == Decimal("0")


def test_unknown_key_and_non_text_rejected(session, user):
    with pytest.raises(ValueError):
        ss.set(session, user, "density", "9")
    with pytest.raises(ValueError):
        ss.set(session, user, "business_name", 5)


def test_density_get_set_audit(session, user):
    assert ss.get_density(session) == Decimal("8.2")
    ss.set_density(session, user, "7.85")
    assert ss.get_density(session) == Decimal("7.85")
    assert session.query(Material).one().density == Decimal("7.85")
    (a,) = _audits(session)
    assert a.before == {"density": "8.2"} and a.after == {"density": "7.85"}


def test_density_100_allowed_and_unchanged_not_audited(session, user):
    ss.set_density(session, user, 100)
    ss.set_density(session, user, 100)
    assert len(_audits(session)) == 1


@pytest.mark.parametrize("bad", ["0", "-1", "100.01", "abc", "NaN", "", None, True])
def test_density_validation(session, user, bad):
    with pytest.raises(ValueError):
        ss.set_density(session, user, bad)
    assert ss.get_density(session) == Decimal("8.2") and _audits(session) == []
