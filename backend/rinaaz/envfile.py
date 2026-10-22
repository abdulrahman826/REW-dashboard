"""KEY=VALUE env files (`config\\rinaaz.env`): `#` comments, blank lines ignored, optional matching quotes, no expansion."""
import re
from pathlib import Path

_KEY = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")


class EnvFileError(Exception):
    pass


def load(path) -> dict:
    """Parse the file. Raises EnvFileError naming the line number (never the line's content: it may be a secret)."""
    try:
        text = Path(path).read_text(encoding="utf-8-sig")
    except OSError as e:
        raise EnvFileError(f"cannot read env file {path}: {e.strerror or type(e).__name__}") from None
    except UnicodeDecodeError:
        raise EnvFileError(f"env file {path} is not valid UTF-8") from None
    values = {}
    for number, raw in enumerate(text.splitlines(), 1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        key, sep, value = line.partition("=")
        key, value = key.strip(), value.strip()
        if not sep or not _KEY.fullmatch(key):
            raise EnvFileError(f"{path}: line {number} is not KEY=VALUE")
        if value[:1] in ("'", '"'):
            if len(value) < 2 or value[-1] != value[0]:
                raise EnvFileError(f"{path}: line {number} has an unterminated quote")
            value = value[1:-1]
        values[key] = value
    return values


def apply(path, environ) -> list:
    """Copy the file's variables into `environ` without overriding any already set. Returns the keys applied."""
    applied = []
    for key, value in load(path).items():
        if key not in environ:
            environ[key] = value
            applied.append(key)
    return applied
