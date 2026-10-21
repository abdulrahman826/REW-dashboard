"""uvicorn rinaaz.main:app --host 0.0.0.0 --port 8000  (set RINAAZ_DB and RINAAZ_SECRET in the environment)"""
import os

from rinaaz.api import create_app

app = create_app(os.environ.get("RINAAZ_DB", "sqlite:///rinaaz.db"),
                 os.environ["RINAAZ_SECRET"])  # required: a long random string, never committed
