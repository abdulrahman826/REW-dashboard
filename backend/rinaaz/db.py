"""Engine, session factory, Decimal-as-text column type, and reference-data seed."""
from decimal import Decimal

from sqlalchemy import String, create_engine, event
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.types import TypeDecorator


class DecStr(TypeDecorator):
    """Store Decimal as TEXT so SQLite never turns it into a float."""
    impl = String
    cache_ok = True

    def process_bind_param(self, value, dialect):
        return None if value is None else str(value if isinstance(value, Decimal) else Decimal(str(value)))

    def process_result_value(self, value, dialect):
        return None if value is None else Decimal(value)


def make_engine(url: str):
    engine = create_engine(url, connect_args={"check_same_thread": False})

    @event.listens_for(engine, "connect")
    def _pragmas(conn, _record):
        cur = conn.cursor()
        cur.execute("PRAGMA foreign_keys=ON")
        cur.execute("PRAGMA journal_mode=WAL")
        cur.close()

    return engine


def make_session_factory(engine) -> sessionmaker[Session]:
    return sessionmaker(engine, expire_on_commit=False)


SEED_THICKNESS_MM = ["1", "1.6", "2", "2.5", "3", "4", "5", "6", "8", "10", "12"]  # Weight!Sheet5 D + Record!AZ
SEED_PAYMENT_MODES = ["Phone Pay", "Google Pay", "Cash"]  # Record!AX17:AX19
DEFAULT_DENSITY = Decimal("8.2")  # owner decision 2026-10-21


def init_db(engine) -> None:
    from rinaaz.models import Base, Material, PaymentMode, ThicknessOption

    Base.metadata.create_all(engine)
    with make_session_factory(engine)() as s:
        if not s.query(Material).count():
            s.add(Material(name="Steel", density=DEFAULT_DENSITY))
        if not s.query(ThicknessOption).count():
            s.add_all(ThicknessOption(mm=Decimal(v)) for v in SEED_THICKNESS_MM)
        if not s.query(PaymentMode).count():
            s.add_all(PaymentMode(name=n) for n in SEED_PAYMENT_MODES)
        s.commit()
