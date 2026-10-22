# RINAAZ

A small order, billing and dues system for a sheet-cutting workshop. It replaces an Excel workbook: you enter each job (size, thickness, pieces, measured weight, price per kg), the app calculates the bill, and it tracks who has paid, who owes, and what the business earned. It runs on one Windows PC, stores everything in a single SQLite file on that PC, and is used from a web browser on the same PC or, optionally, on other devices in the shop network. There is no cloud component.

Status: complete on the `feat/backend-plan-1` branch, nothing published. Several business rules are provisional until the owner confirms them (see `docs/DECISIONS.md`: bill rounding P-1 and profit basis P-2 await the owner's confirmation).

## Features

- **Orders**: cut orders (size, thickness, pieces, measured weight, price per kg) and extra-cutting orders (a plain amount). Edit, search, filter by status, customer and dates.
- **Bills rounded to whole rupees** (half-up, provisional).
- **Live calculation** while typing an order: sheet weight, waste, amount; the owner also sees cost and margin.
- **Estimator and quotation**: forecast weight and sell value from sizes; save an estimate, print a quotation (no cost, margin or scrap on it), turn an estimate into an order.
- **Customers**: contact details, balances, statement, merge duplicates (owner).
- **Payments**: full, partial or credit; an overpayment becomes customer credit; "Apply credit" is explicit; void a payment with a reason (owner).
- **Dues**: who owes what, oldest due date, total outstanding.
- **Reports** (owner): day, week, month or date range; billed, collected, outstanding, margin, scrap sold, profit; charts.
- **Scrap sales** (owner): record real scrap sales; only these count as scrap revenue.
- **Excel export**: orders, dues, payments, reports and customer statements (.xlsx, owner).
- **Printing**: order slip, quotation, customer statement and reports through the browser's print dialog (also "Save as PDF").
- **Two roles**: `owner` sees everything; `assistant` does day-to-day entry and never receives profit, margin, cost, scrap or rate data (enforced by the server, not just hidden in the screen).
- **Audit log** of every change (owner), login throttling, 12-hour sessions.
- **Backups**: nightly verified backups, on-demand backup in the app, optional second copy folder (for example a USB drive), offline restore.

## Quick start (Windows 10/11)

You need Python 3.12 or newer on the PATH and Node.js 20 or newer (Node is used only once, to build the web pages). Both are free downloads: python.org and nodejs.org.

Open PowerShell and run:

```powershell
git clone <address of this repository> rinaaz
cd rinaaz
powershell -NoProfile -ExecutionPolicy Bypass -File ops\windows\install.ps1
powershell -NoProfile -ExecutionPolicy Bypass -File ops\windows\start.ps1
```

`install.ps1` creates the program folder `%LOCALAPPDATA%\rew-dashboard` (outside OneDrive), a Python environment, builds the web pages (needs internet the first time), writes a private configuration file with a generated secret, creates the database, and asks you for the owner's user name and password (8 or more characters). Then open <http://127.0.0.1:8000/> and log in.

Options (add to the `install.ps1` / `start.ps1` command): `-HomeDir <folder>` to install somewhere else (a throw-away folder is good for a trial), `-Port <number>` to use another port, `-Lan` to allow other devices on the shop network (see the operations manual first).

Stop the server with `powershell -NoProfile -ExecutionPolicy Bypass -File ops\windows\stop.ps1`. Check it with `status.ps1`. Keep the repository outside OneDrive if you can (see `docs/OPERATIONS.md`, section "Moving the repository out of OneDrive").

## Documentation

- [docs/OPERATIONS.md](docs/OPERATIONS.md): installing, starting, auto-start, network access, backups, restore, updating, troubleshooting, security.
- [docs/USER_GUIDE.md](docs/USER_GUIDE.md): step-by-step tasks for the owner and the assistant, and what each report figure means.
- [docs/DECISIONS.md](docs/DECISIONS.md): the business rules (and which are provisional).
- [docs/API.md](docs/API.md): the HTTP API contract.
- [docs/VERIFICATION.md](docs/VERIFICATION.md): what was tested, what could not be, and the manual checks left for the owner.

## For developers

Backend (FastAPI + SQLite, `backend/`): create a virtual environment outside OneDrive, `pip install -r backend/requirements.txt`, then from `backend/` run `python -m pytest -q` (about 3 minutes). Frontend (React + TypeScript + Vite, `frontend/`): `npm ci`, then `npm run typecheck`, `npm run lint`, `npm test`, `npm run build`, `npm run e2e` (Playwright, needs Microsoft Edge; set `RINAAZ_PYTHON` to the Python that has the backend requirements installed). Tests use temporary databases only. Never commit `*.db`, `*.env` or secrets; use placeholder names such as "Test Customer A" in tests and examples.
