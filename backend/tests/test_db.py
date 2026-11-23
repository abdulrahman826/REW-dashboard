from datetime import date
from decimal import Decimal

import pytest
from sqlalchemy.exc import IntegrityError

from rinaaz.models import Customer, Job, Material, PaymentMode, ThicknessOption


def test_seed_reference_data(session):
    assert session.query(Material).one().density == Decimal("8.2")
    assert [m.name for m in session.query(PaymentMode).order_by(PaymentMode.id)] == [
        "Phone Pay", "Google Pay", "Cash", "UPI", "Bank transfer", "NEFT/IMPS/RTGS", "Cheque", "Other"]
    assert Decimal("2.5") in [t.mm for t in session.query(ThicknessOption)]


def test_decimal_round_trips_exactly(session, user):
    c = Customer(name="A", name_key="a")
    session.add(c)
    session.flush()
    j = Job(order_no=1, customer_id=c.id, order_date=date(2026, 10, 21), amount_paise=100, profit=Decimal("685.511062528"),
            created_by=user.id)
    session.add(j)
    session.flush()
    session.expire_all()
    assert session.get(Job, j.id).profit == Decimal("685.511062528")


def test_whole_rupee_constraint(session, user):
    c = Customer(name="A", name_key="a")
    session.add(c)
    session.flush()
    session.add(Job(order_no=1, customer_id=c.id, order_date=date(2026, 10, 21), amount_paise=150, profit=Decimal(0),
                    created_by=user.id))
    with pytest.raises(IntegrityError):
        session.flush()
