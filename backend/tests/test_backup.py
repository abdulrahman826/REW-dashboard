"""Backups, verification, pruning and offline restore (D-14, D-17). Everything lives under tmp_path."""
import hashlib
import json
import logging
import os
import sqlite3
import subprocess
import sys
import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from conftest import api_login, build_app
from rinaaz import backup, cli
from rinaaz.api import create_app
from rinaaz.db import SCHEMA_VERSION, init_db, make_engine
from rinaaz.models import AuditLog
from tests.test_authorization import JOB

NOW = datetime(2026, 10, 21, 14, 5, 9)
BACKEND = Path(__file__).resolve().parent.parent


def url_of(path: Path) -> str:
    return f"sqlite:///{path.as_posix()}"


def empty_db(tmp_path, name="src.db") -> Path:
    path = tmp_path / name
    eng = make_engine(url_of(path))
    init_db(eng)
    eng.dispose()
    return path


def dump(path) -> dict:
    """Every table's rows, for comparing two databases."""
    con = sqlite3.connect(f"{Path(path).resolve().as_uri()}?mode=ro", uri=True)
    try:
        names = [r[0] for r in con.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name")]
        return {n: con.execute(f'SELECT * FROM "{n}" ORDER BY 1').fetchall() for n in names}
    finally:
        con.close()


def sha(path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def rewrite_manifest(path: Path) -> None:
    """Make the manifest agree with the (damaged) file so only the integrity checks can catch the damage."""
    manifest = path.with_suffix(".json")
    data = json.loads(manifest.read_text())
    data.update(sha256=sha(path), size_bytes=path.stat().st_size)
    manifest.write_text(json.dumps(data))


def leftovers(folder: Path) -> list[str]:
    return sorted(p.name for p in folder.iterdir())


# ---------------------------------------------------------------- create_backup
def test_backup_equals_source_and_manifest_is_right(tmp_path):
    app = build_app(tmp_path)
    owner = api_login(app, "owner", "ownerpass1")
    owner.post("/api/jobs", json=JOB)
    db_path = tmp_path / "api.db"
    info = backup.create_backup(db_path, tmp_path / "backups", now=NOW)
    assert info.name == "rinaaz-20261021-140509.db"
    copy = tmp_path / "backups" / info.name
    assert dump(copy) == dump(db_path) and len(dump(copy)["jobs"]) == 1
    manifest = json.loads(copy.with_suffix(".json").read_text())
    assert set(manifest) == {"created_at", "size_bytes", "sha256", "schema_version", "verified", "table_counts", "totals"}
    assert manifest["table_counts"]["jobs"] == 1 and manifest["totals"]["billed_paise"] != "0"      # spec F.1 item 6
    assert manifest["sha256"] == sha(copy) and manifest["size_bytes"] == copy.stat().st_size
    assert manifest["schema_version"] == SCHEMA_VERSION and manifest["verified"] is True
    assert manifest["created_at"] == NOW.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    assert (info.sha256, info.size_bytes, info.verified) == (manifest["sha256"], manifest["size_bytes"], True)
    app.state.engine.dispose()


def test_backup_is_one_self_contained_file(tmp_path):
    db_path = empty_db(tmp_path)
    info = backup.create_backup(db_path, tmp_path / "b", now=NOW)
    assert leftovers(tmp_path / "b") == [info.name, "rinaaz-20261021-140509.json"]
    header = (tmp_path / "b" / info.name).read_bytes()[:100]
    assert header[18:20] == b"\x01\x01"          # rollback journal, not WAL: no -wal/-shm needed to open it


def test_second_backup_in_the_same_second_gets_a_suffix(tmp_path):
    db_path = empty_db(tmp_path)
    names = [backup.create_backup(db_path, tmp_path / "b", now=NOW).name for _ in range(3)]
    assert names == ["rinaaz-20261021-140509.db", "rinaaz-20261021-140509-1.db", "rinaaz-20261021-140509-2.db"]
    assert [i.name for i in backup.list_backups(tmp_path / "b")] == names[::-1]       # suffix sorts newer


def test_backup_with_an_open_reader_and_an_uncommitted_writer(tmp_path):
    db_path = empty_db(tmp_path)
    reader = sqlite3.connect(db_path, isolation_level=None)
    reader.execute("BEGIN")
    reader.execute("SELECT count(*) FROM meta").fetchall()          # read transaction stays open
    writer = sqlite3.connect(db_path, isolation_level=None)
    writer.execute("INSERT INTO meta VALUES ('committed', '1')")
    writer.execute("BEGIN IMMEDIATE")
    writer.execute("INSERT INTO meta VALUES ('pending', '1')")      # not committed
    info = backup.create_backup(db_path, tmp_path / "b", now=NOW)
    keys = {k for k, _ in dump(tmp_path / "b" / info.name)["meta"]}
    assert "committed" in keys and "pending" not in keys
    backup.verify_backup(tmp_path / "b" / info.name)
    reader.close(); writer.close()


def test_backup_while_a_writer_keeps_committing(tmp_path):
    db_path = empty_db(tmp_path)
    stop, errors = threading.Event(), []

    def write():
        con = sqlite3.connect(db_path, timeout=30)
        try:
            i = 0
            while not stop.is_set():
                i += 1
                con.execute("INSERT OR REPLACE INTO meta VALUES (?, ?)", (f"k{i % 50}", str(i)))
                con.commit()
        except Exception as e:      # noqa: BLE001
            errors.append(e)
        finally:
            con.close()

    t = threading.Thread(target=write)
    t.start()
    try:
        infos = [backup.create_backup(db_path, tmp_path / "b", now=NOW + timedelta(seconds=i)) for i in range(5)]
    finally:
        stop.set()
        t.join()
    assert errors == []
    for info in infos:
        assert backup.verify_backup(tmp_path / "b" / info.name).verified


def test_failed_backups_leave_nothing_behind(tmp_path, monkeypatch):
    bdir = tmp_path / "b"
    with pytest.raises(backup.BackupError, match="not found"):
        backup.create_backup(tmp_path / "missing.db", bdir, now=NOW)
    assert not (tmp_path / "missing.db").exists()                    # never creates the database it was asked to copy
    garbage = tmp_path / "garbage.db"
    garbage.write_bytes(b"this is not a database" * 100)
    with pytest.raises(backup.BackupError):
        backup.create_backup(garbage, bdir, now=NOW)
    assert leftovers(bdir) == []
    db_path = empty_db(tmp_path)

    def half_copy(src, dst):
        Path(dst).write_bytes(Path(src).read_bytes()[:500])
        raise OSError("disk full")

    monkeypatch.setattr(backup, "_copy_database", half_copy)
    with pytest.raises(backup.BackupError):
        backup.create_backup(db_path, bdir, now=NOW)
    assert leftovers(bdir) == []                                     # no half file that could pass for a backup


def test_a_database_without_a_readable_schema_version_is_not_backed_up(tmp_path):
    db_path = tmp_path / "plain.db"
    con = sqlite3.connect(db_path)
    con.execute("CREATE TABLE t (x)")
    con.commit(); con.close()
    with pytest.raises(backup.BackupError, match="schema"):
        backup.create_backup(db_path, tmp_path / "b", now=NOW)
    assert leftovers(tmp_path / "b") == []


def test_integrity_failure_deletes_the_new_file(tmp_path, monkeypatch):
    db_path = empty_db(tmp_path)
    real = backup._check
    monkeypatch.setattr(backup, "_check", lambda p: (_ for _ in ()).throw(backup.BackupError("integrity check failed")))
    with pytest.raises(backup.BackupError, match="integrity"):
        backup.create_backup(db_path, tmp_path / "b", now=NOW)
    assert leftovers(tmp_path / "b") == []
    monkeypatch.setattr(backup, "_check", real)
    assert backup.create_backup(db_path, tmp_path / "b", now=NOW).verified


def test_copy_dir_gets_both_files_and_is_created(tmp_path):
    db_path = empty_db(tmp_path)
    info = backup.create_backup(db_path, tmp_path / "b", copy_dir=tmp_path / "usb" / "rinaaz", now=NOW)
    for suffix in (".db", ".json"):
        assert (tmp_path / "usb" / "rinaaz" / f"rinaaz-20261021-140509{suffix}").read_bytes() == \
               (tmp_path / "b" / f"rinaaz-20261021-140509{suffix}").read_bytes()
    assert info.verified and backup.verify_backup(tmp_path / "usb" / "rinaaz" / info.name).sha256 == info.sha256


def test_copy_failure_is_distinct_and_the_primary_backup_survives(tmp_path):
    db_path = empty_db(tmp_path)
    blocker = tmp_path / "afile"
    blocker.write_text("x")
    with pytest.raises(backup.BackupCopyError) as e:
        backup.create_backup(db_path, tmp_path / "b", copy_dir=blocker / "sub", now=NOW)
    assert not isinstance(e.value, backup.BackupError)
    assert e.value.info.name == "rinaaz-20261021-140509.db"
    assert backup.verify_backup(tmp_path / "b" / e.value.info.name).verified


# ---------------------------------------------------------------- list / verify
def test_list_backups_newest_first_and_ignores_foreign_files(tmp_path):
    db_path = empty_db(tmp_path)
    bdir = tmp_path / "b"
    for i in (2, 0, 1):
        backup.create_backup(db_path, bdir, now=NOW + timedelta(days=i))
    (bdir / "notes.txt").write_text("keep me")
    (bdir / "rinaaz-notes.db").write_bytes(b"x")
    (bdir / "rinaaz-20300101-000000.db").write_bytes(b"x")                  # right name, no manifest
    (bdir / "rinaaz-20300102-000000.db").write_bytes(b"x")
    (bdir / "rinaaz-20300102-000000.json").write_text("{not json")            # right name, broken manifest
    listed = backup.list_backups(bdir)
    assert [i.name for i in listed] == ["rinaaz-20261023-140509.db", "rinaaz-20261022-140509.db",
                                        "rinaaz-20261021-140509.db"]
    assert all(i.verified for i in listed)
    assert backup.list_backups(tmp_path / "nowhere") == []


def test_list_recomputes_verified_only_on_demand(tmp_path):
    db_path = empty_db(tmp_path)
    info = backup.create_backup(db_path, tmp_path / "b", now=NOW)
    target = tmp_path / "b" / info.name
    data = bytearray(target.read_bytes())
    data[len(data) // 2] ^= 0xFF
    target.write_bytes(bytes(data))
    assert backup.list_backups(tmp_path / "b")[0].verified is True            # stored value, nothing recomputed
    assert backup.list_backups(tmp_path / "b", verify=True)[0].verified is False


def test_verify_detects_flipped_bytes_and_missing_manifest(tmp_path):
    db_path = empty_db(tmp_path)
    info = backup.create_backup(db_path, tmp_path / "b", now=NOW)
    target = tmp_path / "b" / info.name
    assert backup.verify_backup(target).sha256 == info.sha256
    original = target.read_bytes()
    data = bytearray(original)
    data[len(data) // 2] ^= 0xFF
    target.write_bytes(bytes(data))
    with pytest.raises(backup.BackupError, match="checksum"):
        backup.verify_backup(target)
    target.write_bytes(b"X" * 200 + original[200:])                          # damaged header, manifest made to agree
    rewrite_manifest(target)
    with pytest.raises(backup.BackupError, match="database"):
        backup.verify_backup(target)
    target.write_bytes(original)
    target.with_suffix(".json").unlink()
    with pytest.raises(backup.BackupError, match="manifest"):
        backup.verify_backup(target)
    with pytest.raises(backup.BackupError, match="not found"):
        backup.verify_backup(tmp_path / "b" / "nope.db")


# ---------------------------------------------------------------- prune
def make_many(tmp_path, moments):
    db_path = empty_db(tmp_path)
    for when in moments:
        backup.create_backup(db_path, tmp_path / "b", now=when)
    return tmp_path / "b"


def names(bdir):
    return sorted(i.name for i in backup.list_backups(bdir))


def stamp(when):
    return f"rinaaz-{when:%Y%m%d-%H%M%S}.db"


def test_prune_keeps_recent_days_and_the_newest_of_each_month(tmp_path):
    days = [datetime(2026, 9, 1, 2, 0, 0) + timedelta(days=i) for i in range(45)]     # nightly, 1 Sep - 15 Oct
    bdir = make_many(tmp_path, days)
    removed = backup.prune(bdir, keep_daily=3, keep_monthly=12)
    assert names(bdir) == sorted(stamp(d) for d in (datetime(2026, 9, 30, 2), datetime(2026, 10, 13, 2),
                                                     datetime(2026, 10, 14, 2), datetime(2026, 10, 15, 2)))
    assert len(removed) == 41 and set(removed).isdisjoint(names(bdir))
    assert leftovers(bdir) == sorted(n for n in names(bdir)) + sorted(n.replace(".db", ".json") for n in names(bdir)) \
        or sorted(leftovers(bdir)) == sorted(names(bdir) + [n.replace(".db", ".json") for n in names(bdir)])


def test_prune_defaults_30_days_and_12_months(tmp_path):
    moments = [datetime(2025 + (7 + i) // 12, (7 + i) % 12 + 1, 15, 3) for i in range(15)]    # 15 monthly: Aug 2025 - Oct 2026
    moments += [datetime(2026, 10, 1, 4) + timedelta(days=i) for i in range(20)]               # plus 20 daily in Oct 2026
    bdir = make_many(tmp_path, moments)
    backup.prune(bdir)
    kept = names(bdir)
    for gone in (datetime(2025, 8, 15, 3), datetime(2025, 9, 15, 3), datetime(2025, 10, 15, 3), datetime(2026, 10, 15, 3)):
        assert stamp(gone) not in kept
    assert all(stamp(datetime(2026, 10, 1, 4) + timedelta(days=i)) in kept for i in range(20))   # inside the 30 days
    assert all(stamp(datetime(2026, m, 15, 3)) in kept for m in range(1, 10))                    # monthly Jan - Sep 2026
    assert stamp(datetime(2025, 11, 15, 3)) in kept and stamp(datetime(2025, 12, 15, 3)) in kept
    assert len(kept) == 31


def test_prune_keeps_only_the_newest_backup_of_a_day(tmp_path):
    moments = [datetime(2026, 10, 15, 1), datetime(2026, 10, 15, 9), datetime(2026, 10, 15, 20),
               datetime(2026, 10, 14, 6)]
    bdir = make_many(tmp_path, moments)
    backup.prune(bdir)
    assert names(bdir) == sorted([stamp(datetime(2026, 10, 15, 20)), stamp(datetime(2026, 10, 14, 6))])


def test_prune_always_keeps_the_newest_and_never_touches_other_files(tmp_path):
    bdir = make_many(tmp_path, [datetime(2024, 1, 1), datetime(2026, 10, 15), datetime(2026, 10, 14)])
    foreign = {"notes.txt": b"hello", "rinaaz-notes.db": b"x", "pre-restore-20200101-000000.db": b"pre",
               "pre-restore-20200101-000000.json": b"{}", "rinaaz-20200101-000000.db.bak": b"bak",
               "rinaaz-20200101-000000.db.json": b"{}", ".rinaaz-x.tmp": b"t"}
    for n, content in foreign.items():
        (bdir / n).write_bytes(content)
    (bdir / "sub").mkdir()
    backup.prune(bdir, keep_daily=0, keep_monthly=0)
    assert names(bdir) == [stamp(datetime(2026, 10, 15))]                    # only the newest survives
    assert not (bdir / stamp(datetime(2024, 1, 1)).replace(".db", ".json")).exists()   # manifests go with their file
    for n, content in foreign.items():
        assert (bdir / n).read_bytes() == content
    assert (bdir / "sub").is_dir()
    assert backup.prune(tmp_path / "nowhere") == []


# ---------------------------------------------------------------- restore
@pytest.fixture()
def world(tmp_path):
    """A running app with real orders and a payment, plus a backup of that state."""
    bdir = tmp_path / "backups"
    app = build_app(tmp_path, backup_dir=bdir)
    owner = api_login(app, "owner", "ownerpass1")
    first = owner.post("/api/jobs", json=JOB).json()
    owner.post("/api/jobs", json={**JOB, "customer_name": "Test Customer B"})
    assert owner.post("/api/payments", json={"customer_id": first["customer_id"], "job_id": first["id"],
                                             "amount_rupees": 100}).status_code == 201
    db_path = tmp_path / "api.db"
    info = backup.create_backup(db_path, bdir, now=NOW)
    yield dict(app=app, owner=owner, db=db_path, bdir=bdir, info=info, path=bdir / info.name, first=first,
               original=dump(db_path), url=url_of(db_path))
    app.state.engine.dispose()


def alter(world):
    """Delete an order, add a payment and rename a customer, then stop the app so the file can be replaced."""
    owner, first = world["owner"], world["first"]
    assert owner.post(f"/api/jobs/{first['id']}/delete", json={"reason": "oops"}).status_code == 200
    assert owner.post("/api/payments", json={"customer_id": first["customer_id"], "amount_rupees": 7}).status_code == 201
    con = sqlite3.connect(world["db"])
    con.execute("UPDATE customers SET name = 'Altered'")
    con.commit(); con.close()
    altered = dump(world["db"])
    assert altered != world["original"]
    world["app"].state.engine.dispose()
    return altered


def test_restore_round_trip_recovers_a_working_database(world, tmp_path):
    altered = alter(world)
    pre = backup.restore_backup(world["path"], world["db"], world["bdir"])
    assert dump(world["db"]) == world["original"]
    assert pre.parent == world["bdir"] and pre.name.startswith("pre-restore-") and dump(pre) == altered
    assert backup.verify_backup(pre).verified                                  # the safety copy is itself verified
    assert not Path(f"{world['db']}-wal").exists() and not Path(f"{world['db']}-shm").exists()
    assert not Path(f"{world['db']}.restore-tmp").exists()
    # a brand new application on the restored file serves the original orders
    app2 = create_app(world["url"], secret_key="test-secret-test-secret")
    c = api_login(app2, "owner", "ownerpass1")
    assert c.get("/api/health").status_code == 200
    jobs = c.get("/api/jobs").json()
    assert jobs["total"] == 2 and {j["customer"] for j in jobs["items"]} == {"Test Customer A", "Test Customer B"}
    assert next(j for j in jobs["items"] if j["customer"] == "Test Customer A")["paid_paise"] == 10000
    app2.state.engine.dispose()
    # and the restore can itself be undone from the pre-restore copy
    backup.restore_backup(pre, world["db"], world["bdir"])
    assert dump(world["db"]) == altered


def test_restore_into_a_missing_database_file(world, tmp_path):
    target = tmp_path / "fresh" / "new.db"
    target.parent.mkdir()
    assert backup.restore_backup(world["path"], target, world["bdir"]) is None      # nothing to save
    assert dump(target) == world["original"]


def test_corrupted_backup_cannot_be_restored(world):
    world["app"].state.engine.dispose()
    before = world["db"].read_bytes()
    data = bytearray(world["path"].read_bytes())
    data[len(data) // 2] ^= 0xFF
    world["path"].write_bytes(bytes(data))
    with pytest.raises(backup.RestoreRefused, match="verif"):
        backup.restore_backup(world["path"], world["db"], world["bdir"])
    assert world["db"].read_bytes() == before
    assert [p for p in world["bdir"].iterdir() if p.name.startswith("pre-restore")] == []


def test_damaged_header_with_matching_manifest_is_refused_too(world):
    world["app"].state.engine.dispose()
    before = world["db"].read_bytes()
    data = world["path"].read_bytes()
    world["path"].write_bytes(b"X" * 200 + data[200:])
    rewrite_manifest(world["path"])
    with pytest.raises(backup.RestoreRefused):
        backup.restore_backup(world["path"], world["db"], world["bdir"])
    assert world["db"].read_bytes() == before


def test_schema_version_mismatch_is_refused(world):
    con = sqlite3.connect(world["path"])
    con.execute("UPDATE meta SET value = '1' WHERE key = 'schema_version'")
    con.commit(); con.close()
    rewrite_manifest(world["path"])
    manifest = world["path"].with_suffix(".json")
    manifest.write_text(json.dumps({**json.loads(manifest.read_text()), "schema_version": 1}))
    assert backup.verify_backup(world["path"]).schema_version == 1             # a valid backup of another version...
    world["app"].state.engine.dispose()
    before = world["db"].read_bytes()
    with pytest.raises(backup.RestoreRefused, match="schema"):
        backup.restore_backup(world["path"], world["db"], world["bdir"])      # ...is still not restorable here
    assert world["db"].read_bytes() == before


def test_manifest_lying_about_the_schema_version_is_refused(world):
    manifest = world["path"].with_suffix(".json")
    manifest.write_text(json.dumps({**json.loads(manifest.read_text()), "schema_version": SCHEMA_VERSION + 1}))
    with pytest.raises(backup.RestoreRefused):
        backup.restore_backup(world["path"], world["db"], world["bdir"])


def test_restore_refused_while_the_application_holds_the_database(world):
    # the app engine still has pooled connections open: an idle running application
    with pytest.raises(backup.RestoreRefused, match="stop the application first"):
        backup.restore_backup(world["path"], world["db"], world["bdir"])
    # and a connection in the middle of a write is refused as well
    world["app"].state.engine.dispose()
    holder = sqlite3.connect(world["db"], isolation_level=None)
    holder.execute("BEGIN IMMEDIATE")
    with pytest.raises(backup.RestoreRefused, match="stop the application first"):
        backup.restore_backup(world["path"], world["db"], world["bdir"])
    holder.execute("ROLLBACK"); holder.close()
    assert dump(world["db"]) == world["original"]
    assert [p.name for p in world["bdir"].iterdir() if p.name.startswith("pre-restore")] == []
    assert not Path(f"{world['db']}.restore-tmp").exists()
    backup.restore_backup(world["path"], world["db"], world["bdir"])           # free again: works


def test_failure_while_writing_leaves_the_original_byte_identical(world, monkeypatch):
    altered = alter(world)
    before = world["db"].read_bytes()

    def half_copy(src, dst):
        Path(dst).write_bytes(Path(src).read_bytes()[:700])
        raise OSError("disk full")

    monkeypatch.setattr(backup, "_copy_into", half_copy)
    with pytest.raises(backup.BackupError, match="disk full") as e:
        backup.restore_backup(world["path"], world["db"], world["bdir"])
    assert not isinstance(e.value, backup.RestoreRefused)            # the lock check passed; the write itself failed
    assert [p for p in world["bdir"].iterdir() if p.name.startswith("pre-restore")] == []    # F.1a: preserved only after staging passed
    assert world["db"].read_bytes() == before and dump(world["db"]) == altered
    assert not Path(f"{world['db']}.restore-tmp").exists()
    assert not [p for p in world["db"].parent.iterdir() if p.name.startswith((".staging", "replaced"))]


def test_failure_at_the_final_rename_leaves_the_original_byte_identical(world, monkeypatch):
    altered = alter(world)
    before = world["db"].read_bytes()
    real = os.replace

    def replace(src, dst):
        if Path(dst) == world["db"]:
            raise PermissionError("in use")
        return real(src, dst)

    monkeypatch.setattr(backup.os, "replace", replace)
    with pytest.raises(backup.RestoreRefused, match="stop the application first"):
        backup.restore_backup(world["path"], world["db"], world["bdir"])
    assert len([p for p in world["bdir"].iterdir() if p.name.startswith("pre-restore") and p.suffix == ".db"]) == 1
    assert world["db"].read_bytes() == before and dump(world["db"]) == altered      # got as far as the rename, then failed
    assert not Path(f"{world['db']}.restore-tmp").exists()


def test_damaged_current_database_is_still_restorable_and_kept_raw(world):
    world["app"].state.engine.dispose()
    world["db"].write_bytes(b"garbage" * 1000)
    pre = backup.restore_backup(world["path"], world["db"], world["bdir"])
    assert dump(world["db"]) == world["original"]
    assert pre.read_bytes() == b"garbage" * 1000 and pre.name.startswith("pre-restore-")


def test_stale_wal_and_shm_files_are_removed(world):
    world["app"].state.engine.dispose()
    Path(f"{world['db']}-wal").write_bytes(b"stale")
    Path(f"{world['db']}-shm").write_bytes(b"stale")
    backup.restore_backup(world["path"], world["db"], world["bdir"])
    assert not Path(f"{world['db']}-wal").exists() and not Path(f"{world['db']}-shm").exists()
    assert dump(world["db"]) == world["original"]


# ---------------------------------------------------------------- API
@pytest.fixture()
def made(api_owner):
    r = api_owner.post("/api/backups")
    assert r.status_code == 201
    return r.json()


def test_post_backup_returns_the_item_and_audits_it(api_app, api_owner, tmp_path):
    r = api_owner.post("/api/backups")
    item = r.json()
    assert set(item) == {"name", "created_at", "size_bytes", "sha256", "verified", "schema_version"}
    assert item["verified"] is True and item["schema_version"] == SCHEMA_VERSION
    assert (tmp_path / "backups" / item["name"]).stat().st_size == item["size_bytes"]
    assert api_owner.get("/api/backups").json() == [item]
    with api_app.state.session_factory() as s:
        log = s.scalars(select(AuditLog).where(AuditLog.entity == "backup")).one()
    assert log.action == "create" and log.after == {"name": item["name"], "size_bytes": item["size_bytes"]}
    assert log.user_id is not None
    row = api_owner.get("/api/audit", params={"entity": "backup"}).json()
    assert row["total"] == 1 and row["items"][0]["user"] == "owner"


def test_post_backup_prunes_old_ones(api_app, api_owner, tmp_path):
    bdir = tmp_path / "backups"
    backup.create_backup(tmp_path / "api.db", bdir, now=datetime(2020, 1, 1, 1))
    backup.create_backup(tmp_path / "api.db", bdir, now=datetime(2020, 1, 1, 2))
    api_owner.post("/api/backups")
    assert "rinaaz-20200101-010000.db" not in [i["name"] for i in api_owner.get("/api/backups").json()]


def test_download_serves_the_exact_file_as_an_attachment(api_owner, made, tmp_path):
    r = api_owner.get(f"/api/backups/{made['name']}/download")
    assert r.status_code == 200
    assert r.content == (tmp_path / "backups" / made["name"]).read_bytes()
    assert hashlib.sha256(r.content).hexdigest() == made["sha256"]
    assert r.headers["content-disposition"].startswith("attachment") and made["name"] in r.headers["content-disposition"]


@pytest.mark.parametrize("name", [
    "..%2fapi.db", "..%5Capi.db", "%2e%2e%2f%2e%2e%2fapi.db", "api.db", "rinaaz-20261021-140509.json",
    "rinaaz-20261021-140509.db.json", "rinaaz-20261021-140509.DB", "rinaaz-2026-10-21.db", "rinaaz-20261021-140509.db%0a",
    "pre-restore-20261021-140509.db", "rinaaz-20261021-140509.db.", "nope", "rinaaz-20991231-235959.db"])
def test_download_rejects_bad_or_unknown_names_with_404(api_owner, made, tmp_path, name):
    r = api_owner.get(f"/api/backups/{name}/download")
    assert r.status_code == 404 and r.headers["content-type"].startswith("application/json")
    assert "api.db" not in r.text and "SQLite" not in r.text


def test_download_never_serves_files_outside_the_backup_dir(api_owner, tmp_path):
    (tmp_path / "backups").mkdir(exist_ok=True)
    outside = tmp_path / "rinaaz-20261021-140509.db"
    outside.write_bytes(b"secret")
    assert api_owner.get("/api/backups/rinaaz-20261021-140509.db/download").status_code == 404


def test_backup_routes_are_owner_only(api_app, api_asst, made):
    anon = TestClient(api_app)
    for method, path in (("GET", "/api/backups"), ("POST", "/api/backups"),
                         ("GET", f"/api/backups/{made['name']}/download")):
        assert anon.request(method, path).status_code == 401, path
        r = api_asst.request(method, path)
        assert r.status_code == 403 and r.json() == {"detail": "owner only"}, path


def test_backup_routes_without_configuration_are_503(tmp_path):
    app = build_app(tmp_path)                       # no backup_dir
    owner = api_login(app, "owner", "ownerpass1")
    for method, path in (("GET", "/api/backups"), ("POST", "/api/backups"),
                         ("GET", "/api/backups/rinaaz-20261021-140509.db/download")):
        r = owner.request(method, path)
        assert r.status_code == 503 and r.json() == {"detail": "backups not configured"}
    assert api_login(app, "asst", "asstpass12").get("/api/backups").status_code == 403    # auth still comes first


def test_backup_failure_is_a_generic_500_with_a_log_line(api_owner, monkeypatch, caplog):
    def boom(*a, **k):
        raise backup.BackupError("secret C:/private/path detail")

    monkeypatch.setattr(backup, "create_backup", boom)
    with caplog.at_level(logging.ERROR, logger="rinaaz"):
        r = api_owner.post("/api/backups")
    assert r.status_code == 500 and r.json() == {"detail": "backup failed"}
    assert "private" not in r.text
    assert any("backup" in rec.getMessage() for rec in caplog.records)
    assert api_owner.get("/api/audit", params={"entity": "backup"}).json()["total"] == 0


def test_copy_failure_still_returns_the_backup_and_says_so(tmp_path):
    blocker = tmp_path / "afile"
    blocker.write_text("x")
    app = build_app(tmp_path, backup_dir=tmp_path / "backups", backup_copy_dir=blocker / "sub")
    owner = api_login(app, "owner", "ownerpass1")
    r = owner.post("/api/backups")
    assert r.status_code == 201 and r.json()["verified"] is True and "copy_error" in r.json()
    assert len(owner.get("/api/backups").json()) == 1


def test_copy_dir_option_copies_on_post(tmp_path):
    app = build_app(tmp_path, backup_dir=tmp_path / "backups", backup_copy_dir=tmp_path / "usb")
    item = api_login(app, "owner", "ownerpass1").post("/api/backups").json()
    assert "copy_error" not in item and (tmp_path / "usb" / item["name"]).is_file()


# ---------------------------------------------------------------- CLI
@pytest.fixture()
def env(tmp_path, monkeypatch):
    db_path = empty_db(tmp_path, "cli.db")
    for k, v in {"RINAAZ_DB": url_of(db_path), "RINAAZ_SECRET": "s" * 32, "RINAAZ_BACKUP_DIR": str(tmp_path / "bk"),
                 "RINAAZ_LOG_DIR": str(tmp_path / "logs"), "LOCALAPPDATA": str(tmp_path / "localappdata")}.items():
        monkeypatch.setenv(k, v)
    monkeypatch.delenv("RINAAZ_BACKUP_COPY_DIR", raising=False)
    return dict(db=db_path, bdir=tmp_path / "bk", tmp=tmp_path)


def run(capsys, *argv):
    code = cli.main(list(argv))
    out = capsys.readouterr()
    return code, out.out, out.err


def test_cli_backup_prints_one_line_and_lists_it(env, capsys):
    code, out, err = run(capsys, "backup")
    assert code == 0 and err == "" and len(out.strip().splitlines()) == 1
    (info,) = backup.list_backups(env["bdir"])
    assert info.name in out and str(info.size_bytes) in out and "verified" in out
    code, out, _ = run(capsys, "list-backups")
    assert code == 0 and info.name in out and info.created_at in out
    code, out, _ = run(capsys, "verify-backup", info.name)
    assert code == 0 and info.name in out and "ok" in out.lower()
    assert not (env["tmp"] / "localappdata").exists()


def test_cli_backup_with_copy_dir_prints_a_second_line(env, capsys, monkeypatch):
    monkeypatch.setenv("RINAAZ_BACKUP_COPY_DIR", str(env["tmp"] / "usb"))
    code, out, err = run(capsys, "backup")
    assert code == 0 and err == "" and len(out.strip().splitlines()) == 2 and "usb" in out.splitlines()[1]
    assert len(list((env["tmp"] / "usb").glob("*.db"))) == 1


def test_cli_copy_failure_reports_both_and_exits_1(env, capsys, monkeypatch):
    blocker = env["tmp"] / "afile"
    blocker.write_text("x")
    monkeypatch.setenv("RINAAZ_BACKUP_COPY_DIR", str(blocker / "sub"))
    code, out, err = run(capsys, "backup")
    assert code == 1 and "verified" in out and "copy" in err.lower() and len(err.strip().splitlines()) == 1
    assert len(backup.list_backups(env["bdir"])) == 1                            # the primary backup is there


def test_cli_backup_failure_exits_1_with_one_line(env, capsys, monkeypatch):
    env["db"].unlink()
    code, out, err = run(capsys, "backup")
    assert code == 1 and out == "" and len(err.strip().splitlines()) == 1 and "not found" in err


def test_cli_list_backups_empty(env, capsys):
    code, out, _ = run(capsys, "list-backups")
    assert code == 0 and "no backups" in out.lower()


def test_cli_verify_backup_failures(env, capsys):
    run(capsys, "backup")
    (info,) = backup.list_backups(env["bdir"])
    target = env["bdir"] / info.name
    data = bytearray(target.read_bytes())
    data[len(data) // 2] ^= 0xFF
    target.write_bytes(bytes(data))
    code, out, err = run(capsys, "verify-backup", info.name)
    assert code == 1 and out == "" and "checksum" in err and len(err.strip().splitlines()) == 1
    code, _, err = run(capsys, "verify-backup", "rinaaz-20200101-000000.db")
    assert code == 1 and "not found" in err


@pytest.mark.parametrize("name", ["../x.db", "..\\x.db", "x", "C:/windows/x.db", "rinaaz-20261021-140509.db/../x.db"])
def test_cli_rejects_bad_names_as_usage_errors(env, capsys, name):
    for command in (["verify-backup", name], ["restore", name, "--yes"]):
        code, out, err = run(capsys, *command)
        assert code == 2 and "name" in err


def test_cli_restore_needs_yes_then_restores(env, capsys):
    run(capsys, "backup")
    (info,) = backup.list_backups(env["bdir"])
    con = sqlite3.connect(env["db"])
    con.execute("INSERT INTO meta VALUES ('extra', '1')")
    con.commit(); con.close()
    altered = dump(env["db"])
    code, out, err = run(capsys, "restore", info.name)
    assert code == 2 and info.name in out and "--yes" in out and dump(env["db"]) == altered
    assert [p for p in env["bdir"].iterdir() if p.name.startswith("pre-restore")] == []
    code, out, err = run(capsys, "restore", info.name, "--yes")
    assert code == 0 and err == "" and "pre-restore-" in out and len(out.strip().splitlines()) == 1
    assert "extra" not in {k for k, _ in dump(env["db"])["meta"]}
    (pre,) = [p for p in env["bdir"].iterdir() if p.name.startswith("pre-restore") and p.suffix == ".db"]
    assert "extra" in {k for k, _ in dump(pre)["meta"]}


def test_cli_restore_refusals_exit_2(env, capsys):
    run(capsys, "backup")
    (info,) = backup.list_backups(env["bdir"])
    holder = sqlite3.connect(env["db"], isolation_level=None)
    holder.execute("BEGIN IMMEDIATE")
    code, out, err = run(capsys, "restore", info.name, "--yes")
    assert code == 2 and "stop the application first" in err and len(err.strip().splitlines()) == 1
    holder.execute("ROLLBACK"); holder.close()
    (env["bdir"] / info.name).write_bytes(b"corrupt")
    code, out, err = run(capsys, "restore", info.name, "--yes")
    assert code == 2 and "verif" in err
    code, out, err = run(capsys, "restore", "rinaaz-20200101-000000.db", "--yes")
    assert code == 2 and "not found" in err


def test_cli_prune(env, capsys):
    db_path = env["db"]
    for day in range(40):
        backup.create_backup(db_path, env["bdir"], now=datetime(2026, 9, 1, 3) + timedelta(days=day))
    code, out, err = run(capsys, "prune")
    assert code == 0 and err == "" and "pruned 10" in out
    code, out, _ = run(capsys, "prune")
    assert code == 0 and "nothing to prune" in out


def test_cli_missing_configuration_is_a_usage_error(env, capsys, monkeypatch):
    monkeypatch.delenv("RINAAZ_SECRET")
    code, out, err = run(capsys, "backup")
    assert code == 2 and "RINAAZ_SECRET" in err and out == ""


def test_cli_runs_as_a_module_with_exit_codes(env):
    base = {**os.environ, "PYTHONPATH": str(BACKEND)}
    ok = subprocess.run([sys.executable, "-m", "rinaaz.cli", "backup"], cwd=BACKEND, env=base, capture_output=True, text=True)
    assert ok.returncode == 0 and "verified" in ok.stdout and ok.stderr == ""
    name = backup.list_backups(env["bdir"])[0].name
    refused = subprocess.run([sys.executable, "-m", "rinaaz.cli", "restore", name], cwd=BACKEND, env=base,
                             capture_output=True, text=True)
    assert refused.returncode == 2 and "--yes" in refused.stdout
    bad = subprocess.run([sys.executable, "-m", "rinaaz.cli", "verify-backup", "rinaaz-20200101-000000.db"], cwd=BACKEND,
                         env=base, capture_output=True, text=True)
    assert bad.returncode == 1 and bad.stderr.strip()


def test_download_is_audited_with_the_name_only(api_app, api_owner, made):
    assert api_owner.get(f"/api/backups/{made['name']}/download").status_code == 200
    with api_app.state.session_factory() as s:
        log = s.scalars(select(AuditLog).where(AuditLog.entity == "backup", AuditLog.action == "download")).one()
    assert log.after == {"name": made["name"]} and log.user_id is not None


def test_failed_download_writes_no_audit(api_app, api_owner, made):
    assert api_owner.get("/api/backups/rinaaz-20200101-000000.db/download").status_code == 404
    with api_app.state.session_factory() as s:
        assert s.scalars(select(AuditLog).where(AuditLog.action == "download")).all() == []


def test_prune_refuses_when_the_newest_backup_is_in_the_future(tmp_path, caplog):
    future = datetime.now() + timedelta(days=30)
    bdir = make_many(tmp_path, [datetime(2024, 1, 1), datetime(2024, 1, 2), future])
    before = names(bdir)
    with caplog.at_level("WARNING"):
        assert backup.prune(bdir, keep_daily=0, keep_monthly=0) == []
    assert names(bdir) == before and "future" in caplog.text


def test_prune_tolerates_a_newest_backup_within_a_day_of_now(tmp_path):
    bdir = make_many(tmp_path, [datetime(2024, 1, 1), datetime.now() + timedelta(hours=2)])
    assert len(backup.prune(bdir, keep_daily=0, keep_monthly=0)) == 1
