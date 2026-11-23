"""Backups, verification, pruning and offline restore (D-14, D-17).

A backup is a self-contained SQLite file made with the online backup API (safe while the app is writing) plus a JSON
manifest. Restore only ever runs offline: it refuses while another process holds the database."""
import contextlib
import hashlib
import json
import logging
import os
import re
import shutil
import sqlite3
import tempfile
from dataclasses import asdict, dataclass, field, replace
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from rinaaz import db, migrations

log = logging.getLogger("rinaaz.backup")

# [0-9] not \d: Unicode digits must not pass. Always used with fullmatch (a bare `$` would allow a trailing newline).
NAME_RE = re.compile(r"rinaaz-([0-9]{8})-([0-9]{6})(?:-([0-9]+))?\.db")
PRE_RESTORE_RE = re.compile(r"pre-restore-[0-9]{8}-[0-9]{6}(?:-[0-9]+)?\.db")


class BackupError(Exception):
    """A backup, verification or restore could not be completed; nothing half-done is left behind."""


class RestoreRefused(BackupError):
    """A restore precondition failed (bad backup, wrong schema, database in use). The database was not touched."""


class BackupCopyError(Exception):
    """The primary backup succeeded but copying it to the second folder failed. `info` describes the primary."""

    def __init__(self, message: str, info: "BackupInfo"):
        super().__init__(message)
        self.info = info


@dataclass(frozen=True)
class BackupInfo:
    name: str
    created_at: str          # ISO UTC, e.g. 2026-10-21T08:35:09Z
    size_bytes: int
    sha256: str
    schema_version: int
    verified: bool

    def as_dict(self) -> dict:
        return asdict(self)


# ---------------------------------------------------------------- helpers
def manifest_path(path: Path) -> Path:
    return Path(path).with_suffix(".json")


def _sha(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _check(path: Path) -> int:
    """Open read-only, require `PRAGMA integrity_check` == ok, and return the stored schema version."""
    try:
        con = sqlite3.connect(f"{Path(path).resolve().as_uri()}?mode=ro", uri=True, timeout=5)
        try:
            if con.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
                raise BackupError("integrity check failed")
            try:
                row = con.execute("SELECT value FROM meta WHERE key = 'schema_version'").fetchone()
            except sqlite3.OperationalError:        # no meta table
                row = None
        finally:
            con.close()
    except sqlite3.Error as e:
        raise BackupError(f"not a readable database ({e})") from None
    try:
        return int(row[0])
    except (TypeError, ValueError):
        raise BackupError("schema version is not readable from the database") from None


def _parts(name: str) -> tuple[str, int]:
    m = NAME_RE.fullmatch(name)
    return m.group(1) + m.group(2), int(m.group(3) or 0)       # sort key: date+time, then same-second suffix


def _day(name: str) -> date:
    stamp = _parts(name)[0]
    return date(int(stamp[:4]), int(stamp[4:6]), int(stamp[6:8]))


def _write_manifest(final: Path, info: BackupInfo, extras: dict | None = None) -> None:
    data = {k: v for k, v in info.as_dict().items() if k != "name"} | (extras or {})
    tmp = final.parent / f".{final.name}.json.tmp"
    tmp.write_text(json.dumps(data, indent=2), encoding="utf-8")
    os.replace(tmp, manifest_path(final))


def _manifest_extras(path: Path) -> dict:
    """`table_counts` and `totals` as recorded when the backup was made (absent in backups of older programs)."""
    try:
        d = json.loads(manifest_path(path).read_text(encoding="utf-8"))
        return {k: d[k] for k in ("table_counts", "totals") if isinstance(d.get(k), dict)}
    except (OSError, ValueError):
        return {}


def _fingerprint(path: Path) -> dict:
    """Row counts of every table and the legacy report totals, read from the file; {} if they cannot be computed."""
    try:
        con = sqlite3.connect(f"{Path(path).resolve().as_uri()}?mode=ro", uri=True, timeout=5)
        try:
            return {"table_counts": migrations.table_counts(con), "totals": migrations.legacy_totals(con)}
        finally:
            con.close()
    except sqlite3.Error:
        return {}


def _read_manifest(path: Path) -> BackupInfo | None:
    """The manifest as stored (nothing recomputed); None when absent or not a well-formed manifest."""
    try:
        d = json.loads(manifest_path(path).read_text(encoding="utf-8"))
        info = BackupInfo(name=Path(path).name, created_at=d["created_at"], size_bytes=d["size_bytes"],
                          sha256=d["sha256"], schema_version=d["schema_version"], verified=d["verified"])
    except (OSError, ValueError, KeyError, TypeError):
        return None
    ok = (isinstance(info.created_at, str) and isinstance(info.sha256, str) and isinstance(info.verified, bool)
          and all(type(v) is int for v in (info.size_bytes, info.schema_version)))
    return info if ok else None


def _reserve(folder: Path, stem: str, now: datetime) -> Path:
    """Claim a free name `<stem>-YYYYmmdd-HHMMSS[-n].db` by creating it empty (O_EXCL), so two writers never collide."""
    base = f"{stem}-{now:%Y%m%d-%H%M%S}"
    n = 0
    while True:
        path = folder / (f"{base}.db" if n == 0 else f"{base}-{n}.db")
        try:
            os.close(os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY))
            return path
        except FileExistsError:
            n += 1


def _copy_database(db_path: Path, dest: Path, readonly: bool = False) -> None:
    """Consistent copy through SQLite's backup API, converted to a rollback-journal file with no -wal/-shm."""
    src = (sqlite3.connect(f"{Path(db_path).resolve().as_uri()}?mode=ro", uri=True, timeout=30) if readonly
           else sqlite3.connect(db_path, timeout=30))
    try:
        dst = sqlite3.connect(dest)
        try:
            src.backup(dst)
            dst.execute("PRAGMA journal_mode=DELETE")
        finally:
            dst.close()
    finally:
        src.close()


def _snapshot(db_path: Path, folder: Path, stem: str, now: datetime | None) -> BackupInfo:
    """Write `<stem>-<ts>.db` + manifest into `folder`, verified. Written under a temp name and renamed, so a crash
    never leaves a half file that looks valid. Raises BackupError (leaving nothing behind) on any problem."""
    db_path, folder = Path(db_path), Path(folder)
    if not db_path.is_file():
        raise BackupError(f"database not found: {db_path}")
    now = now or datetime.now()
    final = tmp = None
    try:
        folder.mkdir(parents=True, exist_ok=True)
        final = _reserve(folder, stem, now)
        tmp = folder / f".{final.name}.tmp"
        _copy_database(db_path, tmp)
        version = _check(tmp)
        info = BackupInfo(name=final.name, created_at=now.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                          size_bytes=tmp.stat().st_size, sha256=_sha(tmp), schema_version=version, verified=True)
        extras = _fingerprint(tmp)
        os.replace(tmp, final)
        _write_manifest(final, info, extras)
        return info
    except Exception as e:
        for leftover in (tmp, final, final and manifest_path(final), final and final.parent / f".{final.name}.json.tmp"):
            if leftover:
                leftover.unlink(missing_ok=True)
        if isinstance(e, BackupError):
            raise
        raise BackupError(f"backup failed: {e}") from None


def _copy_file(src: Path, dst: Path) -> None:
    """Copy and fsync; written under a temp name and renamed."""
    tmp = dst.parent / f".{dst.name}.tmp"
    try:
        with open(src, "rb") as r, open(tmp, "wb") as w:
            shutil.copyfileobj(r, w, 1 << 20)
            w.flush()
            os.fsync(w.fileno())
        os.replace(tmp, dst)
    finally:
        tmp.unlink(missing_ok=True)


# ---------------------------------------------------------------- public API
def create_backup(db_path, backup_dir, copy_dir=None, now: datetime | None = None) -> BackupInfo:
    info = _snapshot(db_path, Path(backup_dir), "rinaaz", now)
    if copy_dir is not None:
        try:
            target = Path(copy_dir)
            target.mkdir(parents=True, exist_ok=True)
            source = Path(backup_dir) / info.name
            _copy_file(source, target / info.name)
            _copy_file(manifest_path(source), manifest_path(target / info.name))
            if _sha(target / info.name) != info.sha256:
                raise OSError("the copy does not match the backup")
        except OSError as e:
            raise BackupCopyError(f"copy to {copy_dir} failed: {e}", info) from None
    return info


def list_backups(backup_dir, verify: bool = False) -> list[BackupInfo]:
    """Backups in `backup_dir`, newest first. Foreign files and files without a good manifest are ignored. `verified`
    is the stored value unless `verify=True`, which recomputes it (reads every file)."""
    folder = Path(backup_dir)
    found = []
    for p in folder.glob("*.db") if folder.is_dir() else []:
        info = NAME_RE.fullmatch(p.name) and _read_manifest(p)
        if info:
            if verify:
                try:
                    info = verify_backup(p)
                except BackupError:
                    info = replace(info, verified=False)
            found.append(info)
    return sorted(found, key=lambda i: _parts(i.name), reverse=True)


def verify_backup(path) -> BackupInfo:
    """Manifest present, sha256 equals the manifest, integrity_check ok, schema version readable and equal to the
    manifest's. Returns the info recomputed from the file; raises BackupError with the reason otherwise."""
    path = Path(path)
    if not path.is_file():
        raise BackupError("backup not found")
    stored = _read_manifest(path)
    if stored is None:
        raise BackupError("manifest is missing or unreadable")
    if _sha(path) != stored.sha256:
        raise BackupError("checksum does not match the manifest (the file has changed or is damaged)")
    version = _check(path)
    if version != stored.schema_version:
        raise BackupError("schema version does not match the manifest")
    return replace(stored, size_bytes=path.stat().st_size, verified=True)


def prune(backup_dir, keep_daily: int = 30, keep_monthly: int = 12) -> list[str]:
    """Delete old backups and return their names. Kept: the newest backup always; the newest backup of each of the last
    `keep_daily` days and of the last `keep_monthly` calendar months (both counted back from the newest backup's date).
    Files that are not backups (name pattern + manifest) and `pre-restore-*` files are never touched."""
    folder = Path(backup_dir)
    infos = list_backups(folder)
    if not infos:
        return []
    newest = _day(infos[0].name)
    if datetime.strptime(_parts(infos[0].name)[0], "%Y%m%d%H%M%S") > datetime.now() + timedelta(days=1):
        log.warning("not pruning: the newest backup (%s) is dated in the future; check the PC clock", infos[0].name)
        return []
    first_day = newest - timedelta(days=max(keep_daily, 0) - 1)
    first_month = newest.year * 12 + newest.month - max(keep_monthly, 0)       # months with a larger index are kept
    keep, days, months = {infos[0].name}, set(), set()
    for info in infos:                                  # newest first, so the first seen per day / month is its newest
        day = _day(info.name)
        month = day.year * 12 + day.month
        if day >= first_day and day not in days:
            days.add(day)
            keep.add(info.name)
        if month > first_month and month not in months:
            months.add(month)
            keep.add(info.name)
    removed = []
    for info in infos:
        if info.name not in keep:
            (folder / info.name).unlink(missing_ok=True)
            manifest_path(folder / info.name).unlink(missing_ok=True)
            removed.append(info.name)
    return removed


def _require_exclusive(db_path: Path) -> None:
    """Refuse unless nothing else has the database open. `locking_mode=EXCLUSIVE` makes this fail even for an idle
    WAL-mode connection (a plain BEGIN EXCLUSIVE does not), so a running application is detected."""
    refusal = RestoreRefused("the database is in use; stop the application first")
    try:
        con = sqlite3.connect(db_path, timeout=1, isolation_level=None)
    except sqlite3.Error as e:
        raise BackupError(f"cannot open the database: {e}") from None
    try:
        con.execute("PRAGMA locking_mode=EXCLUSIVE")
        con.execute("SELECT count(*) FROM sqlite_master").fetchall()
        con.execute("BEGIN EXCLUSIVE")
        con.execute("ROLLBACK")
    except sqlite3.OperationalError as e:
        if "locked" in str(e) or "busy" in str(e):
            raise refusal from None
        raise BackupError(f"cannot open the database: {e}") from None
    except sqlite3.DatabaseError:
        pass          # not a readable database (the reason for restoring): nothing healthy can be holding it
    finally:
        con.close()


def _copy_into(src: Path, dst: Path) -> None:
    with open(src, "rb") as r, open(dst, "wb") as w:
        shutil.copyfileobj(r, w, 1 << 20)
        w.flush()
        os.fsync(w.fileno())


def _save_current(db_path: Path, backup_dir: Path, now: datetime | None) -> Path:
    """The pre-restore safety copy (verified, with a manifest). A damaged database cannot be snapshotted, so its raw
    bytes (and WAL, which may hold the last commits) are kept instead."""
    try:
        return backup_dir / _snapshot(db_path, backup_dir, "pre-restore", now).name
    except BackupError:
        pass
    try:
        raw = _reserve(backup_dir, "pre-restore", now or datetime.now())      # no manifest: it cannot be restored blindly
        _copy_file(db_path, raw)
        wal = Path(f"{db_path}-wal")
        if wal.exists():
            _copy_file(wal, Path(f"{raw}-wal"))
        return raw
    except OSError as e:
        raise BackupError(f"could not save a copy of the current database, nothing was changed: {e}") from None


@dataclass
class StagedResult:
    """What a staged restore / upgrade / dry run did (spec F.1a)."""
    source_version: int = 0
    applied: list = field(default_factory=list)          # migration steps run on the staged copy
    counts_before: dict = field(default_factory=dict)
    counts_after: dict = field(default_factory=dict)
    totals: dict = field(default_factory=dict)           # legacy report totals (identical before and after)
    pre: Path | None = None                              # verified copy of the database that was replaced
    kept: Path | None = None                             # folder holding the replaced files (never deleted)
    dry_run: bool = False


def _step(hook, n: int) -> None:
    if hook:
        hook(n)


def _stage(source: Path, info: BackupInfo, staging: Path, res: StagedResult, hook, pre_backup) -> Path:
    """Steps 2-5: restore to a temporary database, verify it, migrate it, and prove nothing was lost."""
    staged = staging / "rinaaz.db"
    _step(hook, 2)
    try:
        _copy_into(source, staged)
        if _sha(staged) != info.sha256:
            raise BackupError("the copy does not match the backup")
    except OSError as e:
        raise BackupError(f"restore failed, the database was not changed: {e}") from None
    _step(hook, 3)
    if _check(staged) != info.schema_version:
        raise BackupError("the copy has the wrong schema version")
    con = sqlite3.connect(staged)
    try:
        if con.execute("PRAGMA foreign_key_check").fetchall():
            raise BackupError("the copy fails the foreign key check")
        res.counts_before, res.totals = migrations.table_counts(con), migrations.legacy_totals(con)
        recorded = _manifest_extras(source)
        if recorded and recorded != {"table_counts": res.counts_before, "totals": res.totals}:
            raise BackupError("the backup does not match the row counts and totals recorded in its manifest")
        _step(hook, 4)
        try:
            res.applied = migrations.run_steps(con, pre_backup=pre_backup)
        except migrations.MigrationError as e:
            raise BackupError(str(e)) from None
        _step(hook, 5)
        res.counts_after = migrations.table_counts(con)
        room = migrations.allowed_growth(info.schema_version)          # seeds a step adds on purpose
        lost = {t: (n, a) for t, n in res.counts_before.items() for a in [res.counts_after.get(t)]
                if a is None or not n <= a <= n + room.get(t, 0)}
        if lost:
            raise BackupError(f"row counts changed during migration (table: before, after): {lost}")
        if migrations.legacy_totals(con) != res.totals:
            raise BackupError("the legacy report totals changed during migration")
        from rinaaz.models import Base
        missing = set(Base.metadata.tables) - set(res.counts_after)
        if missing:
            raise BackupError(f"the migrated copy lacks tables: {sorted(missing)}")
    finally:
        con.close()
    if _check(staged) != db.SCHEMA_VERSION:
        raise BackupError("the migrated copy has the wrong schema version")
    return staged


def _checkpoint(db_path: Path) -> None:
    """Fold the live write-ahead log into the main file and confirm it is empty (spec F.1a step 6)."""
    try:
        con = sqlite3.connect(db_path, timeout=1, isolation_level=None)
        try:
            busy = con.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()[0]
        finally:
            con.close()
    except sqlite3.OperationalError as e:
        if "locked" in str(e) or "busy" in str(e):
            raise RestoreRefused("the database is in use; stop the application first") from None
        return                      # unreadable: the raw copy already made is all there is
    except sqlite3.DatabaseError:
        return
    if busy:
        raise RestoreRefused("the database is in use; stop the application first")
    wal = Path(f"{db_path}-wal")
    if wal.exists() and wal.stat().st_size:
        raise BackupError("the write-ahead log is not empty after the checkpoint; nothing was changed")


def _reserve_dir(folder: Path, stem: str, now: datetime) -> Path:
    base = f"{stem}-{now:%Y%m%d-%H%M%S}"
    n = 0
    while True:
        path = folder / (base if n == 0 else f"{base}-{n}")
        try:
            path.mkdir()
            return path
        except FileExistsError:
            n += 1


def _place(staged: Path, db_path: Path, now: datetime) -> Path | None:
    """Step 7: move the live database, -wal and -shm as a unit into a kept `replaced-<time>` folder, then rename the
    staged file into place (same volume, so atomic). Any failure puts everything back."""
    members = [p for p in (db_path, Path(f"{db_path}-wal"), Path(f"{db_path}-shm")) if p.exists()]
    kept, moved = None, []
    try:
        if members:
            kept = _reserve_dir(db_path.parent, "replaced", now)
            for p in members:
                os.replace(p, kept / p.name)
                moved.append(p)
        os.replace(staged, db_path)
    except BaseException:
        for p in reversed(moved):
            os.rename(kept / p.name, p)
        if kept:
            with contextlib.suppress(OSError):
                kept.rmdir()
        raise
    return kept


def _rollback(kept: Path | None, db_path: Path) -> None:
    """Undo step 7 after the placed file failed its checks: the replaced files go back exactly as they were."""
    for suffix in ("", "-wal", "-shm"):
        Path(f"{db_path}{suffix}").unlink(missing_ok=True)
    if kept:
        for p in kept.iterdir():
            os.rename(p, db_path.parent / p.name)
        with contextlib.suppress(OSError):
            kept.rmdir()


def staged_replace(backup_path, db_path, backup_dir, now: datetime | None = None, *, hook=None,
                   keep_staging: bool = False, pre_backup: str | None = None) -> StagedResult:
    """Replace `db_path` with a verified backup, migrating it first if it is older (spec F.1a). Offline only.

    The live file is never restored over and migrated afterwards: the backup is copied to a staging folder beside the
    database, migrated and checked there, the live database is preserved, and only then swapped in. Every failure
    before step 7 leaves the live database untouched; a failure after it is rolled back. `hook(n)` is called as step n
    starts (failure injection in tests)."""
    backup_path, db_path, backup_dir = Path(backup_path), Path(db_path), Path(backup_dir)
    now = now or datetime.now()
    res = StagedResult()
    _step(hook, 1)
    try:
        info = verify_backup(backup_path)
    except BackupError as e:
        raise RestoreRefused(f"backup failed verification: {e}") from None
    res.source_version = info.schema_version
    if not migrations.can_migrate(info.schema_version):
        raise RestoreRefused(f"backup has schema version {info.schema_version} but this program needs "
                             f"{db.SCHEMA_VERSION} and cannot upgrade from it; use a backup made by a matching version")
    if db_path.exists():
        _require_exclusive(db_path)
    staging = db_path.parent / f".staging-{now:%Y%m%d-%H%M%S}"
    shutil.rmtree(staging, ignore_errors=True)
    staging.mkdir(parents=True, exist_ok=True)
    failed = True
    try:
        staged = _stage(backup_path, info, staging, res, hook, pre_backup)
        _step(hook, 6)
        if db_path.exists():
            _require_exclusive(db_path)
            res.pre = _save_current(db_path, backup_dir, now)
            if manifest_path(res.pre).exists():             # a healthy database: fold its WAL into the main file
                _checkpoint(db_path)
        staged_sha = _sha(staged)
        _step(hook, 7)
        try:
            res.kept = _place(staged, db_path, now)
        except PermissionError:
            raise RestoreRefused("the database file is in use; stop the application first") from None
        except OSError as e:
            raise BackupError(f"restore failed, the database was not changed: {e}") from None
        try:
            _step(hook, 8)
            _remove_wal_files(db_path)
            if _sha(db_path) != staged_sha or _check(db_path) != db.SCHEMA_VERSION:
                raise BackupError("verification failed")
        except Exception as e:
            _rollback(res.kept, db_path)
            where = f"; the previous database is saved as {res.pre}" if res.pre else ""
            raise BackupError(f"the restored database failed verification ({e}); the previous database was put "
                              f"back{where}") from None
        failed = False
        return res
    finally:
        if not (failed and keep_staging):
            shutil.rmtree(staging, ignore_errors=True)


def restore_backup(backup_path, db_path, backup_dir, now: datetime | None = None) -> Path | None:
    """Replace `db_path` with a verified backup (staged, see `staged_replace`). Returns the pre-restore copy of the
    database that was replaced (None if there was none)."""
    return staged_replace(backup_path, db_path, backup_dir, now).pre


def dry_run(db_path, *, hook=None) -> StagedResult:
    """Steps 2-5 on a disposable copy of the live database: what an upgrade would do. The live file is opened
    read-only and the copy is deleted afterwards."""
    db_path = Path(db_path)
    if not db_path.is_file():
        raise BackupError(f"database not found: {db_path}")
    tmp = Path(tempfile.mkdtemp(prefix="rinaaz-dryrun-"))
    res = StagedResult(dry_run=True)
    try:
        source = tmp / "source.db"
        try:
            _copy_database(db_path, source, readonly=True)
            version = _check(source)
        except sqlite3.Error as e:
            raise BackupError(f"cannot read the database: {e}") from None
        if not migrations.can_migrate(version):
            raise RestoreRefused(f"the database has schema version {version} and this program ({db.SCHEMA_VERSION}) "
                                 "cannot upgrade from it")
        res.source_version = version
        info = BackupInfo(name="source.db", created_at="", size_bytes=source.stat().st_size, sha256=_sha(source),
                          schema_version=version, verified=True)
        (tmp / "stage").mkdir()
        _stage(source, info, tmp / "stage", res, hook, None)
        return res
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def _remove_wal_files(db_path: Path) -> None:
    for suffix in ("-wal", "-shm"):
        Path(f"{db_path}{suffix}").unlink(missing_ok=True)
