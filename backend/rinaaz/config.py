"""Runtime configuration read from an environment mapping (pass a dict in tests; never touches the repo)."""
import os
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from sqlalchemy.engine import make_url

MIN_SECRET_LENGTH = 32


class ConfigError(Exception):
    pass


@dataclass(frozen=True)
class Config:
    db_url: str
    secret: str
    backup_dir: Path
    log_dir: Path
    session_hours: int = 12
    backup_copy_dir: Path | None = None
    frontend_dist: Path | None = None
    bind_host: str = "127.0.0.1"
    port: int = 8000
    https: bool = False         # behind an HTTPS proxy: the login cookie is never sent over plain http


def _text(env: Mapping, name: str) -> str | None:
    value = (env.get(name) or "").strip()
    return value or None


def _required(env: Mapping, name: str) -> str:
    value = _text(env, name)
    if value is None:
        raise ConfigError(f"{name} is required but not set")
    return value


def _int(env: Mapping, name: str, default: int, low: int, high: int | None = None) -> int:
    raw = _text(env, name)
    if raw is None:
        return default
    try:
        number = int(raw)
    except ValueError:
        raise ConfigError(f"{name} must be a whole number") from None
    if number < low or (high is not None and number > high):
        raise ConfigError(f"{name} must be {low}-{high}" if high else f"{name} must be at least {low}")
    return number


def _path(env: Mapping, name: str) -> Path | None:
    value = _text(env, name)
    return Path(value) if value else None


def _dir(env: Mapping, name: str, leaf: str) -> Path:
    """Explicit variable wins; otherwise %LOCALAPPDATA%\\rew-dashboard\\<leaf>, only if LOCALAPPDATA exists."""
    explicit = _path(env, name)
    if explicit:
        return explicit
    base = _text(env, "LOCALAPPDATA")
    if base is None:
        raise ConfigError(f"{name} is required because LOCALAPPDATA is not set")
    return Path(base) / "rew-dashboard" / leaf


def load_config(environ: Mapping = os.environ) -> Config:
    secret = _required(environ, "RINAAZ_SECRET")
    if len(secret) < MIN_SECRET_LENGTH:   # never echo the value
        raise ConfigError(f"RINAAZ_SECRET must be at least {MIN_SECRET_LENGTH} characters")
    return Config(
        db_url=_required(environ, "RINAAZ_DB"),
        secret=secret,
        session_hours=_int(environ, "RINAAZ_SESSION_HOURS", 12, 1),
        backup_dir=_dir(environ, "RINAAZ_BACKUP_DIR", "backups"),
        backup_copy_dir=_path(environ, "RINAAZ_BACKUP_COPY_DIR"),
        log_dir=_dir(environ, "RINAAZ_LOG_DIR", "logs"),
        frontend_dist=_path(environ, "RINAAZ_FRONTEND_DIST"),
        bind_host=_text(environ, "RINAAZ_HOST") or "127.0.0.1",
        port=_int(environ, "RINAAZ_PORT", 8000, 1, 65535),
        https=bool(_int(environ, "RINAAZ_HTTPS", 0, 0, 1)),
    )


def sqlite_path(db_url: str) -> Path:
    """The database file named by a SQLAlchemy sqlite URL: `sqlite:///C:/x/y.db`, `sqlite:////abs/y.db`, `sqlite:///rel.db`."""
    message = "RINAAZ_DB must be a sqlite URL that names a database file"
    try:
        url = make_url(db_url)
        if url.get_backend_name() != "sqlite" or not url.database or url.database == ":memory:":
            raise ValueError
    except Exception:
        raise ConfigError(message) from None
    return Path(url.database)
