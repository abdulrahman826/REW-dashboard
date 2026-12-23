from pathlib import Path

import pytest

from rinaaz.config import Config, ConfigError, load_config, sqlite_path

GOOD = {"RINAAZ_DB": "sqlite:///x.db", "RINAAZ_SECRET": "s" * 32, "LOCALAPPDATA": r"C:\Users\Test\AppData\Local"}


def test_defaults():
    c = load_config(GOOD)
    assert isinstance(c, Config)
    assert (c.db_url, c.secret, c.session_hours, c.bind_host, c.port) == ("sqlite:///x.db", "s" * 32, 12, "127.0.0.1", 8000)
    assert c.backup_dir == Path(GOOD["LOCALAPPDATA"]) / "rew-dashboard" / "backups"
    assert c.log_dir == Path(GOOD["LOCALAPPDATA"]) / "rew-dashboard" / "logs"
    assert c.backup_copy_dir is None and c.frontend_dist is None


def test_overrides():
    c = load_config(GOOD | {"RINAAZ_SESSION_HOURS": "8", "RINAAZ_BACKUP_DIR": "/b", "RINAAZ_BACKUP_COPY_DIR": "/c",
                            "RINAAZ_LOG_DIR": "/l", "RINAAZ_FRONTEND_DIST": "/f", "RINAAZ_HOST": "0.0.0.0",
                            "RINAAZ_PORT": "9000"})
    assert (c.session_hours, c.bind_host, c.port) == (8, "0.0.0.0", 9000)
    assert (c.backup_dir, c.backup_copy_dir, c.log_dir, c.frontend_dist) == (Path("/b"), Path("/c"), Path("/l"), Path("/f"))


def test_https_is_off_unless_asked_for():
    assert load_config(GOOD).https is False and load_config(GOOD | {"RINAAZ_HTTPS": "1"}).https is True


@pytest.mark.parametrize("https", [False, True])
def test_the_login_cookie_travels_only_over_https_on_an_internet_server(tmp_path, https):
    from fastapi.testclient import TestClient

    from conftest import build_app
    r = TestClient(build_app(tmp_path, https=https)).post("/api/login", json={"username": "owner", "password": "ownerpass1"})
    cookie = r.headers["set-cookie"].lower()
    assert r.status_code == 200 and "httponly" in cookie and ("secure" in cookie) is https


def test_dirs_do_not_need_localappdata_when_explicit():
    env = {"RINAAZ_DB": "d", "RINAAZ_SECRET": "s" * 32, "RINAAZ_BACKUP_DIR": "/b", "RINAAZ_LOG_DIR": "/l"}
    assert load_config(env).log_dir == Path("/l")


@pytest.mark.parametrize("missing", ["RINAAZ_DB", "RINAAZ_SECRET"])
def test_required(missing):
    env = {k: v for k, v in GOOD.items() if k != missing}
    with pytest.raises(ConfigError, match=missing):
        load_config(env)


@pytest.mark.parametrize("value", ["", "  "])
def test_blank_required_is_missing(value):
    with pytest.raises(ConfigError, match="RINAAZ_DB"):
        load_config(GOOD | {"RINAAZ_DB": value})


def test_short_secret():
    with pytest.raises(ConfigError, match="RINAAZ_SECRET.*32"):
        load_config(GOOD | {"RINAAZ_SECRET": "s" * 31})


def test_secret_value_never_in_error():
    with pytest.raises(ConfigError) as e:
        load_config(GOOD | {"RINAAZ_SECRET": "shortsecret"})
    assert "shortsecret" not in str(e.value)


@pytest.mark.parametrize("key,bad", [("RINAAZ_SESSION_HOURS", "0"), ("RINAAZ_SESSION_HOURS", "abc"),
                                     ("RINAAZ_SESSION_HOURS", "-3"), ("RINAAZ_PORT", "0"), ("RINAAZ_PORT", "70000"),
                                     ("RINAAZ_PORT", "http")])
def test_invalid_numbers(key, bad):
    with pytest.raises(ConfigError, match=key):
        load_config(GOOD | {key: bad})


def test_no_localappdata_and_no_explicit_dir():
    env = {k: v for k, v in GOOD.items() if k != "LOCALAPPDATA"}
    with pytest.raises(ConfigError, match="RINAAZ_BACKUP_DIR"):
        load_config(env)
    with pytest.raises(ConfigError, match="RINAAZ_LOG_DIR"):
        load_config(env | {"RINAAZ_BACKUP_DIR": "/b"})


def test_default_environ_is_os_environ(monkeypatch):
    for k, v in GOOD.items():
        monkeypatch.setenv(k, v)
    assert load_config().db_url == "sqlite:///x.db"


@pytest.mark.parametrize("url, expected", [
    ("sqlite:///C:/Users/Test/AppData/Local/rew-dashboard/rinaaz.db", Path("C:/Users/Test/AppData/Local/rew-dashboard/rinaaz.db")),
    ("sqlite:////var/lib/rinaaz/x.db", Path("/var/lib/rinaaz/x.db")),
    ("sqlite:///relative/x.db", Path("relative/x.db")),
    ("sqlite:///C:/with space/x.db?timeout=5", Path("C:/with space/x.db")),
])
def test_sqlite_path(url, expected):
    assert sqlite_path(url) == expected


@pytest.mark.parametrize("url", ["sqlite://", "sqlite:///:memory:", "sqlite:///", "postgresql://u:p@h/db", "nonsense", ""])
def test_sqlite_path_rejects_non_file_databases(url):
    with pytest.raises(ConfigError, match="file"):
        sqlite_path(url)
