"""uvicorn rinaaz.main:app --host 127.0.0.1 --port 8000
Settings come from the environment (RINAAZ_DB and RINAAZ_SECRET are required; see docs/OPERATIONS.md)."""
import sys

from rinaaz.api import create_app_from_config
from rinaaz.config import ConfigError, load_config

try:
    app = create_app_from_config(load_config())
except ConfigError as e:
    sys.exit(f"rinaaz: {e}")        # one line on stderr, exit code 1, no traceback
