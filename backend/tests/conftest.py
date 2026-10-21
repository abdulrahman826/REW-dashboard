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


# ---- API fixtures (shared by test_golden / test_authorization) ----
def build_app(tmp_path, **options):
    """App over a fresh database with an owner and an assistant; options go to create_app."""
    from rinaaz.api import create_app
    from rinaaz.cli import create_user

    url = f"sqlite:///{tmp_path / 'api.db'}"
    create_user(url, "owner", "owner", "ownerpass1")
    create_user(url, "asst", "assistant", "asstpass12")
    return create_app(url, secret_key="test-secret-test-secret", **options)


@pytest.fixture()
def api_app(tmp_path):
    return build_app(tmp_path, backup_dir=tmp_path / "backups")


class FakeClock:
    def __init__(self, now=1_800_000_000.0):
        self.now = now

    def __call__(self):
        return self.now


def api_login(app, username, password):
    from fastapi.testclient import TestClient

    c = TestClient(app)
    assert c.post("/api/login", json={"username": username, "password": password}).status_code == 200
    return c


@pytest.fixture()
def api_owner(api_app):
    return api_login(api_app, "owner", "ownerpass1")


@pytest.fixture()
def api_asst(api_app):
    return api_login(api_app, "asst", "asstpass12")
