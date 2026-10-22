# RINAAZ backend

FastAPI + SQLite API (package `rinaaz`). Installing and running the application is documented once, in the repository root:

- [README.md](../README.md): quick start.
- [docs/OPERATIONS.md](../docs/OPERATIONS.md): setup, start/stop, backups and restore, configuration variables (`RINAAZ_*`), the command line (`python -m rinaaz.cli ...`), troubleshooting.
- [docs/API.md](../docs/API.md): the API contract. [docs/DECISIONS.md](../docs/DECISIONS.md): the business rules.

Developer tests (from this folder, with the project's Python 3.12 virtual environment, created outside OneDrive, after `pip install -r requirements.txt`):

```
python -m pytest -q
```

Tests create their databases under pytest's temporary folders only. Do not commit `*.db`, `*.env` or `RINAAZ_SECRET`.
