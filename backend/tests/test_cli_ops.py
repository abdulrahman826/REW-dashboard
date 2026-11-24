"""CLI operations commands, run as real subprocesses against tmp_path only."""
from rinaaz.db import SCHEMA_VERSION
import json
import os
import signal
import socket
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

import pytest

BACKEND = Path(__file__).resolve().parents[1]
SECRET = "s3cr3t-" + "x" * 40
WIN = sys.platform == "win32"


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture()
def home(tmp_path):
    (tmp_path / "dist").mkdir()
    (tmp_path / "dist" / "index.html").write_text("<html></html>")
    env_file = tmp_path / "rinaaz.env"
    env_file.write_text(
        f"# test settings\nRINAAZ_DB=sqlite:///{(tmp_path / 'data' / 'r.db').as_posix()}\nRINAAZ_SECRET=\"{SECRET}\"\n"
        f"RINAAZ_BACKUP_DIR={tmp_path / 'backups'}\nRINAAZ_LOG_DIR={tmp_path / 'logs'}\n"
        f"RINAAZ_FRONTEND_DIST={tmp_path / 'dist'}\nRINAAZ_PORT={free_port()}\n", encoding="utf-8")
    return tmp_path


def run(home, *args, stdin=None, env_extra=None):
    env = {k: v for k, v in os.environ.items() if not k.startswith("RINAAZ_")}
    env["RINAAZ_ENV_FILE"] = str(home / "rinaaz.env")
    env.update(env_extra or {})
    return subprocess.run([sys.executable, "-m", "rinaaz.cli", *args], cwd=BACKEND, env=env, input=stdin,
                          capture_output=True, text=True, timeout=60)


def test_init_db_is_idempotent(home):
    first, second = run(home, "init-db"), run(home, "init-db")
    assert first.returncode == second.returncode == 0, first.stderr + second.stderr
    assert f"schema version {SCHEMA_VERSION}" in first.stdout and first.stdout == second.stdout
    assert (home / "data" / "r.db").is_file()


def test_create_user_stdin(home):
    ok = run(home, "create-user", "Test User A", "owner", "--password-stdin", stdin="a-long-enough-pw\n")
    assert ok.returncode == 0 and "a-long-enough-pw" not in ok.stdout + ok.stderr
    dup = run(home, "create-user", "test user a", "assistant", "--password-stdin", stdin="a-long-enough-pw\n")
    assert dup.returncode != 0 and "already exists" in dup.stderr
    short = run(home, "create-user", "Test User B", "owner", "--password-stdin", stdin="short\n")
    assert short.returncode != 0 and "password" in short.stderr and "short" not in short.stderr.replace("password", "")
    empty = run(home, "create-user", "Test User B", "owner", "--password-stdin", stdin="")
    assert empty.returncode != 0
    bad = run(home, "create-user", "Test User B", "admin", "--password-stdin", stdin="a-long-enough-pw\n")
    assert bad.returncode == 2


def test_health_url(home):
    out = run(home, "health-url")
    assert out.returncode == 0 and out.stdout.strip().startswith("http://127.0.0.1:") and out.stdout.strip().endswith("/api/health")


def test_malformed_env_file_is_refused(home):
    (home / "rinaaz.env").write_text("RINAAZ_DB=x\nbroken\n")
    out = run(home, "health-url")
    assert out.returncode == 2 and "line 2" in out.stderr


def test_backup_commands_honour_env_file(home):
    assert run(home, "init-db").returncode == 0
    assert run(home, "backup").returncode == 0
    assert "rinaaz-" in run(home, "list-backups").stdout
    assert any((home / "backups").glob("rinaaz-*.db"))


def test_doctor_ok_and_never_prints_secret(home):
    run(home, "init-db")
    run(home, "backup")
    out = run(home, "doctor")
    assert out.returncode == 0, out.stdout + out.stderr
    assert SECRET not in out.stdout + out.stderr and f"schema version {SCHEMA_VERSION}" in out.stdout
    assert "[FAIL]" not in out.stdout and "newest backup" in out.stdout


def test_doctor_warns_about_onedrive_and_fails_on_problems(home):
    (home / "OneDrive").mkdir()
    env = (home / "rinaaz.env").read_text().replace(str(home / "data"), str(home / "OneDrive")) \
        .replace((home / "data").as_posix(), (home / "OneDrive").as_posix())
    (home / "rinaaz.env").write_text(env)
    run(home, "init-db")
    (home / "dist" / "index.html").unlink()
    out = run(home, "doctor")
    assert "OneDrive" in out.stdout and "[WARN]" in out.stdout
    assert out.returncode == 1 and "[FAIL] frontend" in out.stdout
    assert SECRET not in out.stdout + out.stderr


def test_doctor_bad_config(home):
    out = run(home, "doctor", env_extra={"RINAAZ_SECRET": "short"})
    assert out.returncode == 2 and "RINAAZ_SECRET" in out.stderr and "short" not in out.stderr.replace("RINAAZ_SECRET", "")


def test_create_user_stdin_strips_bom_and_only_the_newline(home, monkeypatch):
    env = {k: v for k, v in os.environ.items() if not k.startswith("RINAAZ_")}
    env["RINAAZ_ENV_FILE"] = str(home / "rinaaz.env")
    for user, raw in (("Test User A", b"\xef\xbb\xbfa-long-enough-pw\r\n"), ("Test User B", " sp\u00e4ce pw ".encode() + b"\n")):
        done = subprocess.run([sys.executable, "-m", "rinaaz.cli", "create-user", user, "owner", "--password-stdin"],
                              cwd=BACKEND, env=env, input=raw, capture_output=True, timeout=60)
        assert done.returncode == 0, done.stderr
    from fastapi.testclient import TestClient
    from rinaaz import envfile
    from rinaaz.api import create_app_from_config
    from rinaaz.config import load_config
    for k in [k for k in os.environ if k.startswith("RINAAZ_")]:
        monkeypatch.delenv(k)
    envfile.apply(str(home / "rinaaz.env"), os.environ)
    with TestClient(create_app_from_config(load_config())) as c:
        assert c.post("/api/login", json={"username": "Test User A", "password": "a-long-enough-pw"}).status_code == 200
        assert c.post("/api/login", json={"username": "Test User B", "password": " sp\u00e4ce pw "}).status_code == 200


def wait_for(url, proc, seconds=30):
    end = time.time() + seconds
    while time.time() < end:
        assert proc.poll() is None, proc.stderr.read()
        try:
            return urllib.request.urlopen(url, timeout=2)
        except OSError:
            time.sleep(0.3)
    raise AssertionError("server did not answer")


def test_serve_lifecycle(home):
    assert run(home, "create-user", "Test User A", "owner", "--password-stdin", stdin="a-long-enough-pw\n").returncode == 0
    port = int(run(home, "health-url").stdout.rsplit(":", 1)[1].split("/")[0])
    pid_file = home / "run" / "server.pid"
    env = {k: v for k, v in os.environ.items() if not k.startswith("RINAAZ_")}
    env.update(RINAAZ_ENV_FILE=str(home / "rinaaz.env"), RINAAZ_PID_FILE=str(pid_file))
    flags = subprocess.CREATE_NEW_PROCESS_GROUP if WIN else 0
    proc = subprocess.Popen([sys.executable, "-m", "rinaaz.cli", "serve"], cwd=BACKEND, env=env, creationflags=flags,
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    try:
        health = json.load(wait_for(f"http://127.0.0.1:{port}/api/health", proc))
        assert health["status"] == "ok" and pid_file.read_text().isdigit()   # the venv launcher may sit between us and the server
        req = urllib.request.Request(f"http://127.0.0.1:{port}/api/login", method="POST",
                                     data=json.dumps({"username": "Test User A", "password": "a-long-enough-pw"}).encode(),
                                     headers={"Content-Type": "application/json"})
        assert urllib.request.urlopen(req, timeout=10).status == 200
        proc.send_signal(signal.CTRL_BREAK_EVENT if WIN else signal.SIGTERM)
        assert proc.wait(timeout=30) == 0
        assert not pid_file.exists()
        with socket.socket() as s:
            s.bind(("127.0.0.1", port))        # the port is free again
    finally:
        if proc.poll() is None:
            proc.kill()
        proc.communicate()
