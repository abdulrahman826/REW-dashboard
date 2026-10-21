"""Rotating file log: what is written, and what must never be."""
import logging
from logging.handlers import RotatingFileHandler

import pytest
from fastapi.testclient import TestClient

from rinaaz import logging_setup

from conftest import FakeClock, build_app


@pytest.fixture(autouse=True)
def clean_logger():
    log = logging.getLogger("rinaaz")
    before = list(log.handlers)
    yield
    for h in list(log.handlers):
        if h not in before:
            log.removeHandler(h)
            h.close()


def file_handlers():
    return [h for h in logging.getLogger("rinaaz").handlers if isinstance(h, RotatingFileHandler)]


def read(log_dir):
    for h in file_handlers():
        h.flush()
    return "\n".join(p.read_text(encoding="utf-8") for p in sorted(log_dir.glob("*.log*")))


def test_setup_installs_a_rotating_handler_once(tmp_path):
    log_dir = tmp_path / "logs"
    logging_setup.setup(log_dir)
    logging_setup.setup(log_dir)       # calling again must not duplicate lines
    (h,) = file_handlers()
    assert h.maxBytes == 1_000_000 and h.backupCount == 5 and log_dir.is_dir()
    logging.getLogger("rinaaz.test").info("hello")
    assert read(log_dir).count("hello") == 1
    line = read(log_dir).splitlines()[0]
    assert "INFO" in line and "rinaaz.test" in line      # time, level, logger, message


def test_no_log_dir_means_no_file_logging(tmp_path):
    build_app(tmp_path)
    assert file_handlers() == []


def test_log_has_events_and_no_secrets(tmp_path):
    log_dir = tmp_path / "logs"
    clock = FakeClock()
    app = build_app(tmp_path, log_dir=log_dir, clock=clock)

    @app.get("/api/boom")
    def boom():
        raise RuntimeError("exception-text-with-secret-data")

    c = TestClient(app, client=("10.1.2.3", 4000), raise_server_exceptions=False)
    wrong = "wrong-secret-pw-1"
    for _ in range(5):
        assert c.post("/api/login", json={"username": "owner", "password": wrong}).status_code == 401
    assert c.post("/api/login", json={"username": "owner", "password": "ownerpass1"}).status_code == 429
    assert c.post("/api/login", json={"username": "asst", "password": "asstpass12"}).status_code == 200
    cookie = c.cookies.get("session")
    assert c.post("/api/me/password", json={"current": "asstpass12", "new": "new-secret-pw-2"}).status_code == 200
    assert c.post("/api/me/password", json={"current": "bad-current-pw-3", "new": "never-used-pw-4"}).status_code == 422
    r = c.post("/api/jobs", content=b'{"body-marker": "request-body-secret"}', headers={"content-type": "application/json"})
    assert r.status_code == 422
    assert c.get("/api/boom?token=query-secret").status_code == 500

    text = read(log_dir)
    assert "login failed" in text and "'owner'" in text and "10.1.2.3" in text
    assert "login ok" in text and "'asst'" in text
    assert "locked" in text.lower()
    assert "password changed" in text
    assert "RuntimeError" in text and "/api/boom" in text
    secrets = [wrong, "ownerpass1", "asstpass12", "new-secret-pw-2", "bad-current-pw-3", "never-used-pw-4", cookie,
               "request-body-secret", "exception-text-with-secret-data", "query-secret", "scrypt", "test-secret-test-secret"]
    for secret in secrets:
        assert secret not in text, secret


def test_login_username_cannot_inject_log_lines(tmp_path):
    log_dir = tmp_path / "logs"
    c = TestClient(build_app(tmp_path, log_dir=log_dir))
    c.post("/api/login", json={"username": "x\nFAKE LINE", "password": "whatever1"})
    assert not any(line.startswith("FAKE LINE") for line in read(log_dir).splitlines())
