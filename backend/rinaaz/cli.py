"""python -m rinaaz.cli create-user NAME owner|assistant [--password-stdin]   (prompts for a password otherwise)
python -m rinaaz.cli init-db | serve | doctor | health-url
python -m rinaaz.cli backup | list-backups | verify-backup NAME | restore NAME --yes | prune
python -m rinaaz.cli migrate --dry-run | migrate --yes     (OFFLINE upgrade of an older database, staged)
Settings come from the environment (RINAAZ_DB, RINAAZ_SECRET, RINAAZ_BACKUP_DIR ...); if RINAAZ_ENV_FILE names a
KEY=VALUE file it is loaded first, without overriding variables that are already set.
Exit codes: 0 ok, 1 failure (one-line reason on stderr), 2 usage error or refusal."""
import argparse
import contextlib
import datetime
import getpass
import os
import signal
import socket
import sqlite3
import sys
import tempfile
from pathlib import Path

from rinaaz import backup, envfile, logging_setup, migrations, users
from rinaaz.config import ConfigError, load_config, sqlite_path
from rinaaz.db import init_db, make_engine, make_session_factory
from rinaaz.services import Conflict


def create_user(db_url: str, username: str, role: str, password: str) -> None:
    with contextlib.suppress(ConfigError, OSError):        # a fresh install has no data folder yet
        sqlite_path(db_url).parent.mkdir(parents=True, exist_ok=True)
    engine = make_engine(db_url)
    try:
        init_db(engine)
        with make_session_factory(engine)() as s:
            try:
                users.create_user(s, None, username=username, password=password, role=role)    # same rules as the API
            except Conflict:
                raise SystemExit(f"user {username!r} already exists")
            except ValueError as e:
                raise SystemExit(str(e))
            s.commit()
    finally:
        engine.dispose()        # an idle pooled connection would keep the database file open (and block a restore)


def _ops_command(args) -> int:
    try:
        cfg = load_config()
        db_path = sqlite_path(cfg.db_url)
    except ConfigError as e:
        return _fail(2, e)
    if args.cmd == "health-url":
        host = "127.0.0.1" if cfg.bind_host in ("0.0.0.0", "::") else cfg.bind_host
        print(f"http://{host}:{cfg.port}/api/health")
        return 0
    if args.cmd == "doctor":
        return _doctor(cfg, db_path)
    if args.cmd == "init-db":
        from rinaaz.db import SCHEMA_VERSION, SchemaMismatch
        db_path.parent.mkdir(parents=True, exist_ok=True)
        engine = make_engine(cfg.db_url)
        try:
            init_db(engine)
        except SchemaMismatch as e:
            return _fail(1, e)
        finally:
            engine.dispose()
        print(f"database ready at {db_path}, schema version {SCHEMA_VERSION}")
        return 0
    return _serve(cfg, db_path)


def _serve(cfg, db_path) -> int:
    import uvicorn
    from rinaaz.api import create_app_from_config
    from rinaaz.db import SchemaMismatch
    logging_setup.setup(cfg.log_dir)
    db_path.parent.mkdir(parents=True, exist_ok=True)
    try:
        app = create_app_from_config(cfg)
    except SchemaMismatch as e:
        return _fail(1, e)
    pid_file = Path(os.environ["RINAAZ_PID_FILE"]) if os.environ.get("RINAAZ_PID_FILE") else None
    # uvicorn re-raises a captured signal with the handler it replaced once it has shut down; make that a no-op
    # so the process ends through the normal exit path below (pid file removed) rather than being killed.
    for name in ("SIGINT", "SIGTERM", "SIGBREAK"):
        if hasattr(signal, name):
            signal.signal(getattr(signal, name), lambda *_: None)
    try:
        if pid_file:
            pid_file.parent.mkdir(parents=True, exist_ok=True)
            pid_file.write_text(str(os.getpid()), encoding="ascii")
        uvicorn.Server(uvicorn.Config(app, host=cfg.bind_host, port=cfg.port, log_level="warning")).run()
    except OSError as e:
        return _fail(1, f"cannot serve on {cfg.bind_host}:{cfg.port}: {e.strerror or type(e).__name__}")
    finally:
        if pid_file:
            with contextlib.suppress(OSError):
                pid_file.unlink()
    return 0


def _doctor(cfg, db_path) -> int:
    """One line per check; never prints the secret. Exit 1 only if a check FAILs (warnings are fine)."""
    failed = False

    def line(level, text):
        nonlocal failed
        failed |= level == "FAIL"
        print(f"[{level}] {text}")

    from rinaaz.db import SCHEMA_VERSION
    line("ok", "configuration loaded")
    if "onedrive" in str(db_path).lower():
        line("WARN", f"database path {db_path} is inside OneDrive: sync can corrupt SQLite; move it outside OneDrive")
    if not db_path.parent.is_dir():
        line("FAIL", f"database folder {db_path.parent} does not exist; run init-db")
    elif not db_path.is_file():
        line("WARN", f"database {db_path} does not exist yet; run init-db")
    else:
        try:
            con = sqlite3.connect(f"{db_path.resolve().as_uri()}?mode=ro", uri=True)
            try:
                row = con.execute("SELECT value FROM meta WHERE key='schema_version'").fetchone()
            finally:
                con.close()
            found = row[0] if row else None
            if found == str(SCHEMA_VERSION):
                line("ok", f"database {db_path}, schema version {found}")
            else:
                line("FAIL", f"database schema version is {found or 'missing'} but this program needs {SCHEMA_VERSION}")
        except sqlite3.Error as e:
            line("FAIL", f"cannot read database {db_path}: {type(e).__name__}")
    try:
        if cfg.backup_dir.is_dir():
            with tempfile.TemporaryFile(dir=cfg.backup_dir):
                pass
            line("ok", f"backup folder {cfg.backup_dir} is writable")
        else:
            line("WARN", f"backup folder {cfg.backup_dir} does not exist yet (created by the first backup)")
    except OSError:
        line("FAIL", f"backup folder {cfg.backup_dir} is not writable")
    dist = cfg.frontend_dist
    if dist is None:
        line("WARN", "RINAAZ_FRONTEND_DIST is not set: the web pages will not be served")
    elif (dist / "index.html").is_file():
        line("ok", f"frontend found at {dist}")
    else:
        line("FAIL", f"frontend not found: {dist / 'index.html'} is missing")
    listed = backup.list_backups(cfg.backup_dir)
    if not listed:
        line("WARN", "no backups yet")
    else:
        made = datetime.datetime.strptime(listed[0].created_at, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=datetime.timezone.utc)
        hours = (datetime.datetime.now(datetime.timezone.utc) - made).total_seconds() / 3600
        line("ok" if hours <= 48 else "WARN", f"newest backup {listed[0].name} is {hours:.0f} hours old")
    with socket.socket() as sock:
        try:
            sock.bind((cfg.bind_host, cfg.port))
            line("ok", f"port {cfg.port} is free")
        except OSError:
            line("WARN", f"port {cfg.port} is in use (expected while the application is running)")
    return 1 if failed else 0


def _fail(code: int, message) -> int:
    print(" ".join(str(message).split()), file=sys.stderr)
    return code


def _state(info: backup.BackupInfo) -> str:
    return "verified" if info.verified else "NOT VERIFIED"


def _backup_command(args) -> int:
    try:
        cfg = load_config()
        db_path = sqlite_path(cfg.db_url)
    except ConfigError as e:
        return _fail(2, e)
    folder = cfg.backup_dir
    if args.cmd in ("verify-backup", "restore") and not (
            backup.NAME_RE.fullmatch(args.name) or backup.PRE_RESTORE_RE.fullmatch(args.name)):
        return _fail(2, "invalid backup name (expected rinaaz-YYYYmmdd-HHMMSS.db as shown by list-backups)")
    try:
        if args.cmd == "backup":
            try:
                info = backup.create_backup(db_path, folder, cfg.backup_copy_dir)
            except backup.BackupCopyError as e:           # the primary backup exists: report it and the failed copy
                print(f"backup {e.info.name} {e.info.size_bytes} bytes {_state(e.info)}")
                return _fail(1, e)
            print(f"backup {info.name} {info.size_bytes} bytes {_state(info)}")
            if cfg.backup_copy_dir:
                print(f"copy {cfg.backup_copy_dir / info.name} ok")
        elif args.cmd == "list-backups":
            listed = backup.list_backups(folder)
            print("\n".join(f"{i.name}  {i.created_at}  {i.size_bytes} bytes  schema {i.schema_version}  {_state(i)}"
                            for i in listed) if listed else f"no backups in {folder}")
        elif args.cmd == "verify-backup":
            info = backup.verify_backup(folder / args.name)
            print(f"ok {info.name} sha256 {info.sha256[:12]}... schema {info.schema_version}")
        elif args.cmd == "restore":
            if not args.yes:
                print(f"would restore {args.name} over {db_path}; the current database is first saved as "
                      f"pre-restore-*.db in {folder}; stop the application first, then add --yes to proceed")
                return 2
            res = backup.staged_replace(folder / args.name, db_path, folder)
            upgraded = f" (upgraded from schema {res.source_version}: {', '.join(res.applied)})" if res.applied else ""
            print(f"restored {args.name} over {db_path}{upgraded}; "
                  f"previous database saved as {res.pre or '(there was none)'}")
        elif args.cmd == "migrate":
            return _migrate(cfg, db_path, folder, args)
        elif args.cmd == "prune":
            removed = backup.prune(folder)
            print(f"pruned {len(removed)} backups" if removed else "nothing to prune")
    except backup.RestoreRefused as e:
        return _fail(2, f"refused: {e}")
    except (backup.BackupError, OSError) as e:
        return _fail(1, e)
    return 0


def _migrate(cfg, db_path, folder, args) -> int:
    """Upgrade an older database in a staged copy (spec F.1a); the live file is replaced only after every check passes."""
    from rinaaz.db import SCHEMA_VERSION
    try:
        con = sqlite3.connect(f"{db_path.resolve().as_uri()}?mode=ro", uri=True)
        try:
            version = migrations.stored_version(con)
        finally:
            con.close()
    except (sqlite3.Error, OSError) as e:
        return _fail(1, f"cannot read the database {db_path}: {e}")
    if version == SCHEMA_VERSION:
        print(f"the database is already at schema version {version}; nothing to do")
        return 0
    if version is None or not migrations.can_migrate(version):
        return _fail(2, f"refused: the database has schema version {version or 'missing'} and this program "
                        f"({SCHEMA_VERSION}) cannot upgrade from it; restore a matching backup instead")
    steps = ", ".join(f"{s.from_version}->{s.to_version} {s.name}" for s in migrations.pending(version))
    if args.dry_run:
        res = backup.dry_run(db_path)
        print(f"dry run: schema {res.source_version} -> {SCHEMA_VERSION}: {', '.join(res.applied)}")
        for table in sorted(res.counts_after):
            print(f"  {table}: {res.counts_before.get(table, '(new)')} -> {res.counts_after[table]} rows")
        print("  totals unchanged: " + ", ".join(f"{k}={v}" for k, v in res.totals.items()))
        print("the live database was not changed")
        return 0
    if not args.yes:
        print(f"would upgrade {db_path} from schema {version} to {SCHEMA_VERSION} ({steps}); a verified backup is taken "
              "first and the live file is only replaced after the staged copy passes every check; stop the "
              "application first, run with --dry-run to preview, then add --yes to proceed")
        return 2
    info = backup.create_backup(db_path, folder, cfg.backup_copy_dir)
    backup.verify_backup(folder / info.name)
    print(f"pre-migration backup {info.name}")
    res = backup.staged_replace(folder / info.name, db_path, folder, pre_backup=info.name)
    print(f"upgraded {db_path} from schema {res.source_version} to {SCHEMA_VERSION} ({', '.join(res.applied)}); "
          f"previous database saved as {res.pre}; the replaced files are kept in {res.kept}")
    return 0


def _read_password_stdin() -> str:
    """One line from stdin as bytes: utf-8-sig drops a BOM (PowerShell/.NET pipes add one); only the line end is stripped."""
    return sys.stdin.buffer.readline().decode("utf-8-sig").removesuffix("\n").removesuffix("\r")


def main(argv=None) -> int:
    if os.environ.get("RINAAZ_ENV_FILE"):
        try:
            envfile.apply(os.environ["RINAAZ_ENV_FILE"], os.environ)
        except envfile.EnvFileError as e:
            return _fail(2, e)
    p = argparse.ArgumentParser(prog="python -m rinaaz.cli")
    sub = p.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("create-user")
    c.add_argument("username")
    c.add_argument("role", choices=["owner", "assistant"])
    c.add_argument("--db", default=os.environ.get("RINAAZ_DB"))
    c.add_argument("--password-stdin", action="store_true", help="read the password as one line from stdin")
    sub.add_parser("init-db", help="create the tables and seed data (safe to repeat)")
    sub.add_parser("serve", help="run the application (uvicorn)")
    sub.add_parser("doctor", help="check the installation; never prints secrets")
    sub.add_parser("health-url", help="print the health-check URL")
    sub.add_parser("backup", help="make a verified backup now")
    sub.add_parser("list-backups")
    sub.add_parser("prune", help="delete old backups (keeps 30 daily + 12 monthly)")
    sub.add_parser("verify-backup").add_argument("name")
    m = sub.add_parser("migrate", help="OFFLINE: upgrade an older database in a staged copy")
    m.add_argument("--dry-run", action="store_true", help="migrate a disposable copy and report; changes nothing")
    m.add_argument("--yes", action="store_true", help="really do it")
    r = sub.add_parser("restore", help="OFFLINE: stop the application first")
    r.add_argument("name")
    r.add_argument("--yes", action="store_true", help="really do it")
    args = p.parse_args(argv)
    if args.cmd in ("init-db", "serve", "doctor", "health-url"):
        return _ops_command(args)
    if args.cmd != "create-user":
        return _backup_command(args)
    if not args.db:
        raise SystemExit("Set RINAAZ_DB (or pass --db) to a sqlite URL outside the OneDrive folder; see docs/OPERATIONS.md")
    password = _read_password_stdin() if args.password_stdin else getpass.getpass("Password: ")
    create_user(args.db, args.username, args.role, password)
    print("created", args.username)
    return 0


if __name__ == "__main__":
    sys.exit(main())
