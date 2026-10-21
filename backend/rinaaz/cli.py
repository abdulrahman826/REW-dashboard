"""python -m rinaaz.cli create-user NAME owner|assistant   (prompts for a password)"""
import argparse
import getpass
import os

from rinaaz.db import init_db, make_engine, make_session_factory
from rinaaz.models import User
from rinaaz.security import hash_password


def create_user(db_url: str, username: str, role: str, password: str) -> None:
    engine = make_engine(db_url)
    init_db(engine)
    with make_session_factory(engine)() as s:
        if s.query(User).filter_by(username=username).first():
            raise SystemExit(f"user {username!r} already exists")
        if len(password) < 8:
            raise SystemExit("password must be at least 8 characters")
        s.add(User(username=username, password_hash=hash_password(password), role=role))
        s.commit()


def main() -> None:
    p = argparse.ArgumentParser()
    sub = p.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("create-user")
    c.add_argument("username")
    c.add_argument("role", choices=["owner", "assistant"])
    c.add_argument("--db", default=os.environ.get("RINAAZ_DB"))
    args = p.parse_args()
    if not args.db:
        raise SystemExit("Set RINAAZ_DB (or pass --db) to a sqlite URL outside the OneDrive folder; see backend/README.md")
    create_user(args.db, args.username, args.role, getpass.getpass("Password: "))
    print("created", args.username)


if __name__ == "__main__":
    main()
