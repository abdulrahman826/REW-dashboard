"""python -m rinaaz.cli create-user NAME owner|assistant   (prompts for a password)
python -m rinaaz.cli backup | list-backups | verify-backup NAME | restore NAME --yes | prune
(the backup commands read RINAAZ_DB, RINAAZ_SECRET and RINAAZ_BACKUP_DIR [RINAAZ_BACKUP_COPY_DIR] from the environment).
Exit codes: 0 ok, 1 failure (one-line reason on stderr), 2 usage error or refusal."""
import argparse
import getpass
import os
import sys

from rinaaz import backup
from rinaaz.config import ConfigError, load_config, sqlite_path
from rinaaz.db import init_db, make_engine, make_session_factory
from rinaaz.models import User
from rinaaz.security import hash_password


def create_user(db_url: str, username: str, role: str, password: str) -> None:
    engine = make_engine(db_url)
    try:
        init_db(engine)
        with make_session_factory(engine)() as s:
            if s.query(User).filter_by(username=username).first():
                raise SystemExit(f"user {username!r} already exists")
            if len(password) < 8:
                raise SystemExit("password must be at least 8 characters")
            s.add(User(username=username, password_hash=hash_password(password), role=role))
            s.commit()
    finally:
        engine.dispose()        # an idle pooled connection would keep the database file open (and block a restore)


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
            pre = backup.restore_backup(folder / args.name, db_path, folder)
            print(f"restored {args.name} over {db_path}; previous database saved as {pre or '(there was none)'}")
        elif args.cmd == "prune":
            removed = backup.prune(folder)
            print(f"pruned {len(removed)} backups" if removed else "nothing to prune")
    except backup.RestoreRefused as e:
        return _fail(2, f"refused: {e}")
    except (backup.BackupError, OSError) as e:
        return _fail(1, e)
    return 0


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="python -m rinaaz.cli")
    sub = p.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("create-user")
    c.add_argument("username")
    c.add_argument("role", choices=["owner", "assistant"])
    c.add_argument("--db", default=os.environ.get("RINAAZ_DB"))
    sub.add_parser("backup", help="make a verified backup now")
    sub.add_parser("list-backups")
    sub.add_parser("prune", help="delete old backups (keeps 30 daily + 12 monthly)")
    sub.add_parser("verify-backup").add_argument("name")
    r = sub.add_parser("restore", help="OFFLINE: stop the application first")
    r.add_argument("name")
    r.add_argument("--yes", action="store_true", help="really do it")
    args = p.parse_args(argv)
    if args.cmd != "create-user":
        return _backup_command(args)
    if not args.db:
        raise SystemExit("Set RINAAZ_DB (or pass --db) to a sqlite URL outside the OneDrive folder; see backend/README.md")
    create_user(args.db, args.username, args.role, getpass.getpass("Password: "))
    print("created", args.username)
    return 0


if __name__ == "__main__":
    sys.exit(main())
