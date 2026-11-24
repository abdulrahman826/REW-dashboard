"""Engine, session factory, Decimal-as-text column type, and reference-data seed."""
from decimal import Decimal

from sqlalchemy import String, create_engine, event, inspect, text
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
MORE_PAYMENT_MODES = ["UPI", "Bank transfer", "NEFT/IMPS/RTGS", "Cheque", "Other"]   # also added by schema step 4 -> 5
DEFAULT_DENSITY = Decimal("8.2")  # owner decision 2026-10-21


SCHEMA_VERSION = 10  # bump with any table/column change AND add a step to rinaaz.migrations (D-17)


class SchemaMismatch(Exception):
    def __init__(self, found, expected):
        self.found, self.expected = found, expected
        super().__init__(
            f"Database schema version is {found or 'missing'} but this program needs {expected}. "
            "Restore a backup made by a matching version of the program, or contact the maintainer. "
            "The program will not start on a mismatched database.")


class UpgradeRequired(SchemaMismatch):
    """An older database that the ordered migration steps can bring up to date (never done at startup)."""

    def __init__(self, found, expected):
        super().__init__(found, expected)
        self.args = (f"Database schema version is {found} and this program needs {expected}. The database must be "
                     "upgraded first: stop the application and run `migrate --yes` (update.ps1 does this for you; "
                     "a verified backup is taken first and the live file is only replaced after the copy passes "
                     "every check). The program will not start on an older database.",)


def _stored_version(engine) -> str | None:
    """None for a database that has tables but no recorded version (e.g. created before versioning)."""
    if "meta" not in inspect(engine).get_table_names():
        return None
    with engine.connect() as c:
        return c.execute(text("SELECT value FROM meta WHERE key='schema_version'")).scalar()


def init_db(engine) -> None:
    from rinaaz import migrations, schema_v5, schema_v6, schema_v7, schema_v8, schema_v9
    from rinaaz.models import Base, Material, Meta, PaymentMode, SchemaMigration, ThicknessOption

    if inspect(engine).get_table_names():   # existing database: only verify it; an older one is migrated offline
        found = _stored_version(engine)
        if found != str(SCHEMA_VERSION):
            if found and found.isdigit() and migrations.can_migrate(int(found)):
                raise UpgradeRequired(found, str(SCHEMA_VERSION))
            raise SchemaMismatch(found, str(SCHEMA_VERSION))
    Base.metadata.create_all(engine)
    with engine.begin() as conn:                      # triggers and the partial index (not declarable in SQLAlchemy)
        schema_v5.ensure_objects(conn.exec_driver_sql)
        schema_v6.ensure_objects(conn.exec_driver_sql)
        schema_v7.ensure_objects(conn.exec_driver_sql)
        schema_v8.ensure_objects(conn.exec_driver_sql)
        schema_v9.ensure_objects(conn.exec_driver_sql)
        schema_v6.seed_categories(conn.exec_driver_sql)
    with make_session_factory(engine)() as s:
        if s.get(Meta, "schema_version") is None:
            s.add(Meta(key="schema_version", value=str(SCHEMA_VERSION)))
            s.add(SchemaMigration(version=SCHEMA_VERSION, name="initial schema",
                                  applied_at=migrations._now(), pre_backup=None))
        if not s.query(Material).count():
            s.add(Material(name="Steel", density=DEFAULT_DENSITY))
        if not s.query(ThicknessOption).count():
            s.add_all(ThicknessOption(mm=Decimal(v)) for v in SEED_THICKNESS_MM)
        if not s.query(PaymentMode).count():
            s.add_all(PaymentMode(name=n) for n in SEED_PAYMENT_MODES + MORE_PAYMENT_MODES)
        s.commit()
