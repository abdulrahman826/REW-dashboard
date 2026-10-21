"""Static serving of the built frontend, security headers, and production wiring (main.py / create_app_from_config)."""
import logging
import os
import subprocess
import sys
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from rinaaz.api import create_app_from_config
from rinaaz.config import Config, ConfigError, load_config
from tests.conftest import api_login, build_app

INDEX = "<!doctype html><title>Rinaaz</title><div id=root></div>"
SECURITY = {"x-content-type-options": "nosniff", "x-frame-options": "DENY", "referrer-policy": "same-origin"}


@pytest.fixture()
def dist(tmp_path):
    d = tmp_path / "site" / "dist"
    (d / "assets").mkdir(parents=True)
    (d / "index.html").write_text(INDEX)
    (d / "assets" / "app-abc123.js").write_text("console.log(1)")
    (d / "assets" / "app-abc123.css").write_text("body{}")
    (tmp_path / "site" / "secret.txt").write_text("TOP SECRET")        # outside dist, next to it
    (d / "secret-in-dist.txt").write_text("ROOT FILE")                 # inside dist but not under assets/
    return d


@pytest.fixture()
def app(tmp_path, dist):
    return build_app(tmp_path, frontend_dist=dist)


@pytest.fixture()
def client(app):
    return TestClient(app)


@pytest.mark.parametrize("path", ["/", "/orders/12", "/customers", "/index.html", "/some/deep/client/route"])
def test_index_served_for_root_and_client_routes(client, path):
    r = client.get(path)
    assert r.status_code == 200 and r.text == INDEX
    assert r.headers["content-type"].startswith("text/html")
    assert r.headers["cache-control"] == "no-cache"


def test_assets_are_immutable_and_typed(client):
    r = client.get("/assets/app-abc123.js")
    assert r.status_code == 200 and r.text == "console.log(1)"
    assert r.headers["cache-control"] == "public, max-age=31536000, immutable"
    assert "javascript" in r.headers["content-type"]
    assert client.get("/assets/app-abc123.css").headers["content-type"].startswith("text/css")


def test_missing_asset_is_404_not_index(client):
    r = client.get("/assets/nope.js")
    assert r.status_code == 404 and INDEX not in r.text


@pytest.mark.parametrize("path", [
    "/assets/..%2f..%2fsecret.txt", "/assets/..%2fsecret-in-dist.txt", "/assets/../../secret.txt",
    "/assets/%2e%2e/%2e%2e/secret.txt", "/assets/..%5c..%5csecret.txt", "/assets/..\\..\\secret.txt",
    "/assets/%2e%2e%2f%2e%2e%2fsecret.txt", "/assets//etc/passwd", "/assets/C:/Windows/win.ini",
    "/assets/app-abc123.js%00.png", "/assets/./../index.html", "/assets/..%2f..%2fsite%2fsecret.txt",
])
def test_asset_traversal_never_escapes(client, path):
    r = client.get(path)
    assert "TOP SECRET" not in r.text and "ROOT FILE" not in r.text
    assert r.status_code == 404 or r.text == INDEX                  # either refused or the harmless index fallback


@pytest.mark.parametrize("path", ["/..%2f", "/..%2f..%2f", "/%2e%2e%2fsecret.txt", "/..\\secret.txt", "/secret-in-dist.txt"])
def test_other_traversal_only_yields_index(client, path):
    r = client.get(path)
    assert r.status_code == 200 and r.text == INDEX


@pytest.mark.parametrize("path", ["/api/nothing", "/api/nothing/at/all", "/api", "/api/"])
def test_unknown_api_path_is_json_404(client, path):
    r = client.get(path)
    assert r.status_code == 404 and r.json() == {"detail": "Not Found"}
    assert r.headers["content-type"].startswith("application/json")


@pytest.mark.parametrize("method", ["POST", "PUT", "DELETE"])
def test_unknown_api_path_is_json_404_for_every_method(client, method):
    r = client.request(method, "/api/nothing")
    assert r.status_code == 404 and r.json() == {"detail": "Not Found"}


def test_routes_added_after_create_app_still_win(app, client):
    app.get("/api/late")(lambda: {"late": True})
    assert client.get("/api/late").json() == {"late": True}


def test_unknown_api_path_is_json_404_when_logged_in_too(app):
    c = api_login(app, "owner", "ownerpass1")
    assert c.get("/api/nothing").json() == {"detail": "Not Found"}


def test_api_keeps_working_and_is_not_cached(client):
    r = client.get("/api/health")
    assert r.status_code == 200 and r.headers["cache-control"] == "no-store"
    for k, v in SECURITY.items():
        assert r.headers[k] == v


def test_error_responses_carry_headers_too(client):
    r = client.get("/api/me")                    # 401
    assert r.status_code == 401 and r.headers["cache-control"] == "no-store"
    assert r.headers["x-frame-options"] == "DENY"


def test_security_headers_on_html_and_assets(client):
    for path in ("/", "/orders/1", "/assets/app-abc123.js"):
        r = client.get(path)
        for k, v in SECURITY.items():
            assert r.headers[k] == v, path
    assert "no-store" not in client.get("/").headers["cache-control"]


def test_file_downloads_keep_their_own_cache_header(app):
    c = api_login(app, "owner", "ownerpass1")
    r = c.get("/api/export/dues.xlsx")
    assert r.status_code == 200 and r.headers["cache-control"] == "no-store"
    assert r.headers["content-disposition"].startswith("attachment")


def test_head_works(client):
    for path in ("/", "/orders/3", "/assets/app-abc123.js"):
        r = client.head(path)
        assert r.status_code == 200 and r.content == b""
    assert client.head("/").headers["cache-control"] == "no-cache"


@pytest.mark.parametrize("method", ["POST", "PUT", "DELETE", "PATCH"])
@pytest.mark.parametrize("path", ["/", "/orders/12", "/assets/app-abc123.js"])
def test_non_get_on_static_paths_is_405(client, method, path):
    assert client.request(method, path).status_code == 405


def test_existing_api_method_rules_are_unchanged(client):
    assert client.post("/api/health").status_code == 405


# ---- frontend not built ----
@pytest.mark.parametrize("make", [lambda tmp: None, lambda tmp: tmp / "no-such-dist", lambda tmp: tmp])  # last: no index.html
def test_missing_dist_gives_503_page_but_api_works(tmp_path, make):
    c = TestClient(build_app(tmp_path, frontend_dist=make(tmp_path)))
    r = c.get("/")
    assert r.status_code == 503 and "Frontend not built" in r.text and "run the build" in r.text
    assert r.headers["cache-control"] == "no-store"
    for k, v in SECURITY.items():
        assert r.headers[k] == v
    assert c.get("/api/health").status_code == 200
    assert c.get("/api/nothing").json() == {"detail": "Not Found"}
    assert c.get("/assets/x.js").status_code == 404
    assert c.get("/docs").status_code == 404                       # no fallback page without a build


def test_dist_built_later_is_picked_up_without_restart(tmp_path):
    d = tmp_path / "dist"
    c = TestClient(build_app(tmp_path, frontend_dist=d))
    assert c.get("/").status_code == 503
    (d / "assets").mkdir(parents=True)
    (d / "index.html").write_text(INDEX)
    assert c.get("/").text == INDEX


# ---- production wiring ----
def make_cfg(tmp_path, dist=None, copy=None):
    env = {"RINAAZ_DB": f"sqlite:///{(tmp_path / 'prod.db').as_posix()}", "RINAAZ_SECRET": "k" * 40,
           "RINAAZ_BACKUP_DIR": str(tmp_path / "bk"), "RINAAZ_LOG_DIR": str(tmp_path / "logs"),
           "RINAAZ_SESSION_HOURS": "7"}
    if dist:
        env["RINAAZ_FRONTEND_DIST"] = str(dist)
    if copy:
        env["RINAAZ_BACKUP_COPY_DIR"] = str(copy)
    return load_config(env)


@pytest.fixture()
def _logging_cleanup():
    yield
    logger = logging.getLogger("rinaaz")
    for h in [h for h in logger.handlers if getattr(h, "_rinaaz_file", False)]:
        logger.removeHandler(h)
        h.close()


def test_create_app_from_config_wires_everything(tmp_path, dist, _logging_cleanup):
    app = create_app_from_config(make_cfg(tmp_path, dist, tmp_path / "usb"))
    try:
        assert isinstance(app, FastAPI)
        o = app.state.options
        assert o["db_path"] == tmp_path / "prod.db" and o["backup_dir"] == tmp_path / "bk"
        assert o["backup_copy_dir"] == tmp_path / "usb" and o["frontend_dist"] == dist and o["session_hours"] == 7
        assert app.state.session_hours == 7
        assert (tmp_path / "logs" / "rinaaz.log").exists()                # logging_setup.setup ran
        c = TestClient(app)
        assert c.get("/orders/1").text == INDEX
        assert c.get("/api/health").status_code == 200
    finally:
        app.state.engine.dispose()


def test_create_app_from_config_rejects_non_sqlite(tmp_path, _logging_cleanup):
    cfg = Config(db_url="postgresql://x/y", secret="k" * 40, backup_dir=tmp_path, log_dir=tmp_path / "logs")
    with pytest.raises(ConfigError, match="RINAAZ_DB"):
        create_app_from_config(cfg)


BACKEND = Path(__file__).resolve().parent.parent


def run_main(env_extra):
    env = {k: v for k, v in os.environ.items() if not k.startswith("RINAAZ_")} | env_extra
    return subprocess.run([sys.executable, "-c", "import rinaaz.main"], cwd=BACKEND, env=env, capture_output=True,
                          text=True, timeout=60)


@pytest.mark.parametrize("env,name", [({}, "RINAAZ_SECRET"), ({"RINAAZ_SECRET": "s" * 40}, "RINAAZ_DB")])
def test_main_fails_with_one_clear_line_without_env(env, name):
    r = run_main(env)
    assert r.returncode == 1 and r.stdout == ""
    assert "Traceback" not in r.stderr
    lines = r.stderr.strip().splitlines()
    assert len(lines) == 1 and name in lines[0]


def test_main_short_secret_message_never_echoes_it():
    r = run_main({"RINAAZ_DB": "sqlite:///x.db", "RINAAZ_SECRET": "shortsecretvalue"})
    assert r.returncode == 1 and "Traceback" not in r.stderr and "shortsecretvalue" not in r.stderr
    assert "RINAAZ_SECRET" in r.stderr and len(r.stderr.strip().splitlines()) == 1


def test_main_builds_app_from_environment(tmp_path, dist, monkeypatch, _logging_cleanup):
    monkeypatch.setenv("RINAAZ_DB", f"sqlite:///{(tmp_path / 'm.db').as_posix()}")
    monkeypatch.setenv("RINAAZ_SECRET", "m" * 40)
    monkeypatch.setenv("RINAAZ_BACKUP_DIR", str(tmp_path / "bk"))
    monkeypatch.setenv("RINAAZ_LOG_DIR", str(tmp_path / "logs"))
    monkeypatch.setenv("RINAAZ_FRONTEND_DIST", str(dist))
    sys.modules.pop("rinaaz.main", None)
    import rinaaz.main as m
    try:
        assert isinstance(m.app, FastAPI)
        assert TestClient(m.app).get("/").text == INDEX
    finally:
        m.app.state.engine.dispose()
        sys.modules.pop("rinaaz.main", None)
