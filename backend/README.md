# Rinaaz backend

FastAPI + SQLite API for orders, payments, dues, estimates and reports. This is the backend only; the frontend and deployment (Windows service, backups) are later plans.

## Install

Create the virtual environment **outside** the OneDrive folder, then install:

```bash
python -m venv ~/.venvs/rew-dashboard
source ~/.venvs/rew-dashboard/Scripts/activate        # PowerShell: ~\.venvs\rew-dashboard\Scripts\Activate.ps1
cd backend
pip install -r requirements.txt
```

## Run the tests

From `backend/`:

```bash
python -m pytest -q
```

## Run the server

The database must live outside OneDrive. These blocks keep it in `%LOCALAPPDATA%\rew-dashboard`.

Git Bash:

```bash
cd backend
export RINAAZ_SECRET="$(python -c 'import secrets;print(secrets.token_hex(32))')"
mkdir -p "$LOCALAPPDATA/rew-dashboard"
export RINAAZ_DB="sqlite:///$(cygpath -m "$LOCALAPPDATA")/rew-dashboard/rinaaz.db"
python -m rinaaz.cli create-user <name> owner     # prompts for a password, 8+ characters
python -m uvicorn rinaaz.main:app --host 127.0.0.1 --port 8000
```

PowerShell:

```powershell
cd backend
$env:RINAAZ_SECRET = python -c "import secrets;print(secrets.token_hex(32))"
New-Item -ItemType Directory -Force "$env:LOCALAPPDATA\rew-dashboard" | Out-Null
$env:RINAAZ_DB = "sqlite:///$($env:LOCALAPPDATA -replace '\\','/')/rew-dashboard/rinaaz.db"
python -m rinaaz.cli create-user <name> owner     # prompts for a password, 8+ characters
python -m uvicorn rinaaz.main:app --host 127.0.0.1 --port 8000
```

`RINAAZ_SECRET` and `RINAAZ_DB` must be set again in every new terminal. Changing the secret only signs everyone out.

`--host 127.0.0.1` keeps the server reachable from this PC only. `--host 0.0.0.0` exposes it to the whole local network; use it only deliberately.

## Roles

- `owner`: everything, including profit figures.
- `assistant`: day-to-day entry; profit is hidden.

Create more users with the same `create-user` command (`owner` or `assistant`). Interactive API docs (`/docs`, `/openapi.json`) are disabled.

Do not commit `*.db` files or `RINAAZ_SECRET`.

## Known limitations

- No login rate limiting.
- The rounding mode (half-up) and computing profit from the billed (rounded) amount are provisional until the owner confirms them.
- Credit is not auto-applied to later orders.
- Deleting an order leaves its payments as customer credit.
- The assistant must type the sheet cost and scrap rate to create orders.
