# Project handoff (status: all planned work built and verified; ready for owner acceptance)

Read this after any context reset, then verify the repo (`git status`, `git log --oneline | head`) instead of trusting it.

## Repo and constraints
- Branch `feat/backend-plan-1`, **nothing pushed** (remote `origin` = the owner's public, empty GitHub repo). Do not push without the owner's explicit approval.
- History was rewritten twice to remove real customer names and the Windows user name (verified 0 occurrences with `git log --all -p | grep -i`). Pre-rewrite bundles are outside the repo in `%LOCALAPPDATA%\rew-dashboard-backups\*.bundle` (they still contain the removed text; the owner may delete them).
- Public-repo rules: placeholders only ("Test Customer A"), no secrets, no `*.db`/`*.env`, no workbook data, no personal paths.
- Binding docs: `docs/DECISIONS.md` (business rules + provisional points P-1, P-2; finalized D-19..D-22), `docs/API.md`, `docs/OPERATIONS.md`, `docs/USER_GUIDE.md`, `docs/VERIFICATION.md`, plans in `docs/superpowers/plans/`.

## What exists
Backend (FastAPI + SQLite, `backend/rinaaz`): orders/bills (whole-rupee), live calc, estimates/quotation data, customers (+merge), payments (partial, credit, void, apply-credit, detach on delete), dues, reports (billed/collected/outstanding/margin/scrap sold/profit), scrap sales, Excel exports, audit, users/settings, login throttle + session expiry, idempotent money POSTs (schema v3), WAL-safe backups + offline restore, static frontend serving, CLI for operations.
Frontend (React + TypeScript + Vite, `frontend/`): every screen listed in the plan, role-aware, accessible, printable.
Operations (`ops/windows/*.ps1`): install, build, deploy, start/stop/restart/status, scheduled tasks (+watchdog), backup, restore, firewall (dry-run verified), update, uninstall, diagnose, and four drills.

## Evidence (see docs/VERIFICATION.md for commands)
Backend 764 tests; frontend 498 unit tests (stable on an idle machine, two runs); e2e 16/16 (Edge, real backend, temp DB); drills Lifecycle/BackupRestore/CrashRecovery/Lan PASS; fresh-clone install 23/23 (earlier run).

## Unverified here (owner checks are listed in docs/VERIFICATION.md)
Real firewall rule and "At startup" task (need Administrator), real reboot, second LAN device, physical printer, a 12-hour session wait, desktop Excel opening the exports.

## Open business decisions (docs/DECISIONS.md)
- **P-1 rounding mode**: half-up to whole rupees is applied everywhere (D-19) but is **awaiting the owner's confirmation**; do not mark it permanently approved.
- **P-2 profit basis**: profit from the rounded billed amount (D-20), confirm with P-1.
- Decided (no longer open): scrap sales tracked separately and counted in profit only when recorded (D-21); printout header only from Settings, never hardcoded (D-22). Tests: `backend/tests/test_rounding_consistency.py` (22 tests, half-up ties, same amount on every surface, unsold scrap not profit).

## Resume commands
```
git status --short; git log --oneline | head -12
# backend (from backend/): <venv python> -m pytest -q          (about 4 min)
# frontend (from frontend/): npm run typecheck && npm run lint && npm test && npm run build
# e2e (from frontend/):      RINAAZ_PYTHON=<venv python> npm run e2e
# drills:  powershell -NoProfile -ExecutionPolicy Bypass -File ops\windows\drills\Test-Lifecycle.ps1 -HomeDir $env:TEMP\rz-drill -Port 8765
```
