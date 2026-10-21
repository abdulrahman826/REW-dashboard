"""uvicorn rinaaz.main:app --host 127.0.0.1 --port 8000  (set RINAAZ_DB and RINAAZ_SECRET in the environment)"""
import os

from rinaaz.api import create_app

if "RINAAZ_DB" not in os.environ:
    raise RuntimeError("Set RINAAZ_DB to a sqlite URL outside the OneDrive folder (see backend/README.md)")
app = create_app(os.environ["RINAAZ_DB"],
                 os.environ["RINAAZ_SECRET"])  # required: a long random string, never committed
