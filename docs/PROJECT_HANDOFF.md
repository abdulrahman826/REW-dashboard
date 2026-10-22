# Project handoff (resume point)

Updated 2026-10-22. Read this first after any context reset, then verify the repo (`git status`, `git log --oneline | head`) instead of trusting it.

## Repo and constraints
- Repo `C:\Users\<user>\OneDrive\Desktop\REW-dashboard`, branch `feat/backend-plan-1`, **nothing pushed** (remote `origin` = github.com/abdulrahman826/REW-dashboard, PUBLIC and empty). Do not push without explicit user approval.
- History was rewritten to remove real customer names / Windows user path (0 occurrences verified with `git log --all -p | grep -i`); pre-rewrite bundle is outside the repo in `%LOCALAPPDATA%\rew-dashboard-backups\pre-privacy-rewrite.bundle` (contains the names; user may delete). Keep it clean: use only "Test Customer A/B/..." in code, tests, docs.
- Public repo: no secrets, no `*.db`, no `*.env`, no workbook data. Venv: `C:\Users\<user>\.venvs\rew-dashboard` (Python). `frontend/node_modules` is a junction to `C:\Users\<user>\.rew-build\frontend-node_modules` (keeps OneDrive from syncing it). Scratch/ledger: `.superpowers/sdd/` (git-ignored; per-task reports `p2a-*`, `p2b-*`, `p3-*`; `progress.md`).
- Binding docs: `docs/DECISIONS.md` (business rules D-1..D-18, provisional P-1..P-4), `docs/API.md` (contract), plans in `docs/superpowers/plans/` (backend-extensions, frontend, operations). Original audit docs/data live only in the old scratch workspace (not in the repo).
- Not elevated: firewall rule and "run at startup" task cannot be executed here (scripts have -DryRun); a real reboot and a second LAN device cannot be tested here.

## Done and verified (commits on the branch, oldest first)
Backend plan 1 (calc, db, services, reports, auth, API) -> plan 2A (12 tasks: settings/users, payments v2 with credit/void/detach and write lock, customers merge, orders v2, estimates v2, scrap sales + reports v2 + dashboard, Excel exports, audit viewer + login throttle + session expiry, backups + offline restore, static serving) -> review fixes `23fb1ff`. Backend tests: **743 passing** (last full run at `4cd2057`; the suite takes ~3 min, run it only at milestones).
Frontend (React+TS+Vite, in `frontend/`): scaffold/auth/layout `5a97227`; orders list/detail/form with live calc `3b46b20`; estimator/estimates/quotation `9dcd9d7`; customers/payments/dues `0d59e8d`; dashboard/reports/scrap/export/print `25d20b5`; settings/users/backups/audit/account `48c00f1`. Frontend tests: **417 passing**; each page was exercised against the real backend in the built-in browser (see reports `p2b-task-*-report.md`).
Operations: CLI (`init-db`, `serve`, `doctor`, `create-user --password-stdin`, env file) `4cd2057`; Windows install/build/deploy/start/stop/restart/status scripts + `Test-Lifecycle.ps1` drill (PASS, run for real) `3f73c85`.
Money rules implemented (D-1..D-5): outstanding and credit never netted; unpaid != collected; unsold scrap never profit; profit = margin on billed orders + scrap sold; overpay -> credit; apply-credit explicit; delete order detaches payments to credit; void payments owner-only; assistant never sees profit/margin/cost/scrap/rates (recursive leak scans in tests); orders created by the assistant use owner default rates and are flagged `rates_source=default`.

## In flight when this was written (verify with git status; agents may have committed)
- Frontend Task 10 (responsive/a11y/polish, error boundary, offline banner, shortcuts, unsaved prompt, axe, print CSS, favicon): uncommitted edits present in `frontend/` until its agent commits `feat(frontend): responsive, accessibility and polish pass`.
- Ops Task 3 (scheduled tasks, backup.ps1, restore.ps1, firewall.ps1, update/uninstall/diagnose, drills Test-BackupRestore / Test-CrashRecovery / Test-Lan, plus CLI fix: `create-user --password-stdin` must strip a UTF-8 BOM): uncommitted edits in `backend/rinaaz/cli.py`, `backend/tests/test_cli_ops.py`, `ops/windows/`.
If an agent died, inspect the diff, run its gate (frontend: `npm run typecheck && npm run lint && npm test && npm run build` in `frontend/`; backend: focused tests), finish and commit with the messages above.

## Remaining tasks (in order)
1. Land the two in-flight tasks above (review each diff; run gates).
2. Plan 2B Task 11 - Playwright end-to-end suite (`frontend/e2e`, Edge channel, real backend on a temp DB, harness creates owner+assistant): owner/assistant login+permissions, session expiry, assistant network log has no forbidden keys, order -> live calc vs workbook vector (12x48 in, 2 mm, 2 pcs, 10 kg, 145/kg, density 7.9, rates 70/33 => sheet weight 11.742944256, amount 1450, margin 627.9939..., est scrap 57.5171...), edit/delete with payment -> credit, estimate -> quotation -> order, partial/full/over payment, apply credit, void, customer merge conserving balances, reports reconcile, Excel export parsed, settings density used by next order, backup + audit, backend stop/start recovery banner. (If usage is tight: a shorter scripted run of the main flows is acceptable; say so.)
3. Plan 3 Task 4 - docs: `docs/OPERATIONS.md` (Windows setup, start/stop, auto-start, LAN access incl. Private profile + firewall + router reservation + no port forwarding, backups, step-by-step restore, update, troubleshooting, security notes), `docs/USER_GUIDE.md`, root `README.md`. The frontend Backups page names `docs/OPERATIONS.md` and `restore.ps1 -Name <file>`.
4. Plan 3 Task 5 - `docs/VERIFICATION.md`: record real commands/results (backend suite, frontend gates, e2e, the four drills, fresh-clone install using only the README). List unverified items: elevated firewall/at-startup task, real reboot, second LAN device, physical printer.
5. Final whole-repo review (opus), fix findings in ONE fix batch, final privacy scan (`git log --all -p | grep -i -E "<customer-name patterns>"` must print nothing; no `*.db`/`*.env` tracked), then the final report (feature checklist, test commands/results, limitations, exact Windows startup/LAN/backup/restore instructions, branch+commit summary, ready-for-use statement). Do not push.

## Known issues / notes
- Backend `create-user --password-stdin` BOM bug (fix in ops Task 3).
- Export totals are SUM formulas without cached values (blank in non-calculating viewers).
- Provisional business points (docs/DECISIONS.md P-1..P-4): rounding mode half-up, profit from billed (rounded) amount, whether scrap sales are tracked, business header text.
- In-memory login throttle (resets on restart); stateless cookies (revoked via credential_version only).
- `tests` for the backend are slow (~3 min) because of scrypt hashing and thread tests.

## Resume commands
```
cd C:\Users\<user>\OneDrive\Desktop\REW-dashboard
git status --short; git log --oneline | head -12
# backend (from backend/):  C:/Users/<user>/.venvs/rew-dashboard/Scripts/python.exe -m pytest -q <focused file>
# frontend (from frontend/): npm run typecheck && npm run lint && npm test && npm run build
# ops drill (PowerShell):   powershell -NoProfile -ExecutionPolicy Bypass -File ops\windows\drills\Test-Lifecycle.ps1 -HomeDir $env:TEMP\rz-drill -Port 8765
```
Dispatch pattern: briefs via `.superpowers/sdd/` scripts (`task-brief PLAN N OUT`), conventions in `.superpowers/sdd/conventions*.md`; one implementer agent per task (sonnet), independent review for money/auth-critical code (sonnet/opus), commits sequential, never `git add -A`.
