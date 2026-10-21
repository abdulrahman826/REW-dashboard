import pytest

from rinaaz.db import init_db, make_engine, make_session_factory
from rinaaz.models import User


@pytest.fixture()
def engine(tmp_path):
    eng = make_engine(f"sqlite:///{tmp_path / 'test.db'}")
    init_db(eng)
    return eng


@pytest.fixture()
def session(engine):
    with make_session_factory(engine)() as s:
        s.add(User(username="owner", password_hash="x", role="owner"))
        s.flush()
        yield s


@pytest.fixture()
def user(session):
    return session.query(User).filter_by(username="owner").one()
