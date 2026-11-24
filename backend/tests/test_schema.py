from datetime import date
from decimal import Decimal

import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError

from rinaaz.db import SCHEMA_VERSION, SchemaMismatch, init_db, make_engine, make_session_factory
from rinaaz.models import Customer, Job, Meta, Payment, PaymentMode, ScrapSale, Setting


def _job(user, cust, **kw):
    return Job(order_no=kw.pop("order_no", 1), customer_id=cust.id, order_date=date(2026, 10, 21), amount_paise=100,
               profit=Decimal(0), created_by=user.id, **kw)


@pytest.fixture()
def cust(session):
    c = Customer(name="Test Customer A", name_key="test customer a")
    session.add(c)
    session.flush()
    return c


def test_schema_version_written(session):
    assert SCHEMA_VERSION == 10
    assert session.get(Meta, "schema_version").value == str(SCHEMA_VERSION)


def test_init_db_is_idempotent(engine):
    init_db(engine)
    init_db(engine)
    with make_session_factory(engine)() as s:
        assert s.query(Meta).count() == 1
        assert s.query(PaymentMode).count() == 8


@pytest.mark.parametrize("stored", ["1", "99", "x"])
def test_version_mismatch_refuses(engine, stored):
    with engine.begin() as c:
        c.execute(text("UPDATE meta SET value=:v WHERE key='schema_version'"), {"v": stored})
    with pytest.raises(SchemaMismatch) as e:
        init_db(engine)
    assert e.value.found == stored and e.value.expected == str(SCHEMA_VERSION)
    assert "backup" in str(e.value) and "maintainer" in str(e.value)


def test_missing_version_in_existing_db_refuses(engine):
    with engine.begin() as c:
        c.execute(text("DELETE FROM meta"))
    with pytest.raises(SchemaMismatch) as e:
        init_db(engine)
    assert e.value.found is None


def test_v1_database_without_meta_table_refuses(tmp_path):
    eng = make_engine(f"sqlite:///{tmp_path / 'old.db'}")
    with eng.begin() as c:
        c.execute(text("CREATE TABLE users (id INTEGER PRIMARY KEY)"))
    with pytest.raises(SchemaMismatch) as e:
        init_db(eng)
    assert e.value.found is None


def test_new_columns_exist_and_default(session, user, cust):
    j = _job(user, cust)
    session.add(j)
    p = Payment(customer_id=cust.id, paid_on=date(2026, 10, 21), amount_paise=100, created_by=user.id)
    session.add(p)
    session.flush()
    assert j.rates_source == "entered"
    assert (p.voided_at, p.void_reason, p.voided_by) == (None, None, None)
    assert session.query(PaymentMode).first().active is True
    assert user.created_at is not None
    assert cust.merged_into_id is None


def test_merged_into_is_a_foreign_key(session, cust):
    other = Customer(name="Test Customer B", name_key="test customer b")
    session.add(other)
    session.flush()
    cust.merged_into_id = other.id
    session.flush()
    cust.merged_into_id = 9999
    with pytest.raises(IntegrityError):
        session.flush()


def test_rates_source_check(session, user, cust):
    session.add(_job(user, cust, rates_source="default"))
    session.flush()
    session.add(_job(user, cust, order_no=2, rates_source="guess"))
    with pytest.raises(IntegrityError):
        session.flush()


def _scrap(user, **kw):
    base = dict(sold_on=date(2026, 10, 21), weight_kg=Decimal("12.5"), amount_paise=50000, created_by=user.id)
    return ScrapSale(**(base | kw))


def test_scrap_sale_round_trip(session, user):
    s = _scrap(user, buyer="Test Buyer")
    session.add(s)
    session.flush()
    session.expire_all()
    got = session.get(ScrapSale, s.id)
    assert got.weight_kg == Decimal("12.5") and got.amount_paise == 50000
    assert got.created_at is not None and got.voided_at is None


@pytest.mark.parametrize("paise", [0, -100, 150])
def test_scrap_sale_amount_must_be_positive_whole_rupees(session, user, paise):
    session.add(_scrap(user, amount_paise=paise))
    with pytest.raises(IntegrityError):
        session.flush()


def test_setting_table(session):
    session.add(Setting(key="business_name", value="Test Works"))
    session.flush()
    assert session.scalars(select(Setting.value)).one() == "Test Works"
