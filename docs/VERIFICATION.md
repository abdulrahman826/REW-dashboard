# Verification record

Run on 2026-10-22 on the development PC (Windows 11, Windows PowerShell 5.1, Python 3.12.4, Node 24, Microsoft Edge), not elevated, on branch `feat/backend-plan-1` at commit `771ac53` plus the documentation commit that contains this file. All runs used temporary databases, temporary `RINAAZ_HOME` folders and free ports; nothing touched the real installation in `%LOCALAPPDATA%\rew-dashboard`, real scheduled tasks or the firewall. After the runs no RINAAZ scheduled task, firewall rule, python process or temp folder was left.

## 1. Automated test suites

| Command (folder) | Result | Time |
|---|---|---|
| `python -m pytest -q` (`backend/`) | **744 passed**, 1 warning (the known httpx/Starlette deprecation) | 254.6 s |
| `npm run typecheck` (`frontend/`) | exit 0, no errors | 7 s |
| `npm run lint` | exit 0, no findings | 8 s |
| `npm test` (Vitest, 48 files, 481 tests) | **481 passed in the final run**, but see the flaky test below | about 21 s |
| `npm run build` | exit 0, built | 8 s |
| `RINAAZ_PYTHON=<venv python> npm run e2e` (Playwright, Microsoft Edge, real backend on a temp database) | **15 passed** | 38.5 s |

**Flaky frontend unit test (defect, not fixed here):** `src/routes.test.tsx > the root path is the dashboard for both roles` (and once `src/a11y.test.tsx > axe: owner /`) fails intermittently with `Unable to find role="heading" ... "Dashboard"`. Four runs: 479/481 (while the backend suite ran in parallel), 480/481, 480/481, 481/481. It is the first test of its file, waiting for a lazily loaded route with the default 1 s `findBy*` timeout on a slow machine; the application itself is fine (the e2e suite and the drills exercise the same page). Suggested fix: a larger timeout for that test (for example `findByRole(..., { timeout: 5000 })`). The frontend is outside this documentation task.

## 2. Operations drills (`powershell -NoProfile -ExecutionPolicy Bypass -File ops\windows\drills\<name>.ps1`)

Each uses its own temp home, a free port and unique temp task names, and prints PASS/FAIL per check. Lines marked `[FAIL]` inside a drill's log are the scripts' correct refusals being provoked on purpose.

| Drill | Result | Time | What it proves |
|---|---|---|---|
| `Test-Lifecycle` | **PASS**, 26 checks | 117 s | install (secret generated, env file readable by owner and SYSTEM only), start, second start is a no-op, real API login, order created, graceful stop, order persisted after restart, `restart.ps1`, re-install keeps secret and data, secret/password never in output or logs |
| `Test-BackupRestore` | **PASS**, 42 checks | 185 s | backup + verify, restore against a running server refused, damaged backup and path-like names refused, cancelled without confirmation, real restore with `pre-restore` copy, `update.ps1` success and forced-failure roll-back, `diagnose.ps1` redaction, backup task registered/run/removed under a temp name, uninstall keeps data, `-PurgeData` needs the typed words |
| `Test-CrashRecovery` | **PASS**, 25 checks | 233 s | registered a real per-user scheduled task (temp name): settings as designed; a killed server was started again by the task's every-minute trigger in **34.6 s**; `stop.ps1` is respected (nothing restarted 75 s later); stale pid file recovery; `-AtStartup` refused without elevation |
| `Test-Lan` | **PASS**, 18 checks; 2 SKIPPED | 107 s | LAN mode listens on 0.0.0.0 and answers on this PC's LAN address; loopback-only mode refuses the LAN address; `firewall.ps1 -DryRun` prints the exact rule and changes nothing; non-elevated run refused |

SKIPPED in `Test-Lan`: creating the real firewall rule (needs Administrator) and a connection from a second device.

## 3. Fresh-clone install

Procedure: `git clone` of the local repository (file path, current branch `feat/backend-plan-1`, commit `53a39fc`, which is this commit before this file and one wording fix were added) into a temp folder; then only the commands of the README quick start, with `-HomeDir` (temp) and `-Port` (free) added: `powershell -NoProfile -ExecutionPolicy Bypass -File ops\windows\install.ps1 ...` (builds the web pages with `npm ci` + `npm run build`, installs pip packages), `start.ps1`, then API checks. Script: temp file, 23 checks, **all PASS**, 454 s in the last run (earlier runs of the same procedure took 279 to 431 s; the first two attempts found harness mistakes, below).

PASS: clone; install (venv, build, packages, config, database, owner); start; web page served at `/`; login through the API as owner; create an order (12 x 48 in, 2 mm, 2 pcs, 10 kg at Rs 145/kg: amount 1450, order no. 1); stop (port closed); start again; **order persisted**; `status.ps1` healthy; `backup.ps1`; a second order added; `restore.ps1 -Name <backup> -Yes` -> only the first order remains and a `pre-restore-*.db` exists; the "forgot owner password" procedure of docs/OPERATIONS.md section 13 (server stopped, `cli create-user ownerreset owner`, `cli doctor`, login as `ownerreset`, reset the real owner's password in the users API, log in with the new password, deactivate `ownerreset`, which then cannot log in); `install.ps1 -Lan` writes `RINAAZ_HOST=0.0.0.0`; editing the env file back to `127.0.0.1` and `restart.ps1` gives a loopback-only listener; cleanup (`uninstall.ps1 -PurgeData`, temp folder deleted).

Findings from this run:
1. `install.ps1 -Lan:$false` fails when started with `powershell -File` ("Cannot process argument transformation on parameter 'Lan'"). It works only in-process. Documentation fixed (docs/OPERATIONS.md section 8 now says to edit `RINAAZ_HOST` in `rinaaz.env`). Not a script defect worth changing.
2. The owner questions of `install.ps1` are asked on the console and cannot be answered by piping text (a piped attempt hung at the prompt and was killed). `-OwnerPassword` is a SecureString and cannot be given with `-File`. Documented. The fresh-clone run therefore supplied the owner through a `-Command` wrapper calling `install.ps1 -OwnerName ... -OwnerPassword <SecureString>`; the README quick start itself (interactive prompts) was not typed by hand here.
3. A fresh clone has no `frontend\dist` (it is git-ignored), so the install really needs Node 20+ and internet. The README says so.
4. Harness mistakes (mine, not product defects): a function named `R` collided with the `r` alias of `Invoke-History`; the exit-code check captured the script's output; a Windows path with `\r` was mangled. All fixed; the final run is clean.

## 4. Verified versus unverified

| Item | Status | Evidence or reason |
|---|---|---|
| Backend logic, API, authorization, exports, backups, restore (library level) | VERIFIED | 744 tests |
| Frontend build, types, lint, unit tests | VERIFIED (unit tests flaky, see 1) | section 1 |
| Browser flows against the real backend (orders, live calculation, payments, credit, estimates, merge, reports, Excel, settings, backups, audit, outage banner, session expiry dialog, invalid input) | VERIFIED | 15 e2e tests, Edge |
| Install, start, stop, restart, status, persistence, secret handling | VERIFIED | Lifecycle drill, fresh clone |
| Backup, verify, restore (offline), pre-restore copy, update and roll-back, diagnose redaction | VERIFIED | BackupRestore drill, fresh clone |
| Per-user scheduled task, crash restart via the every-minute trigger, deliberate stop respected | VERIFIED (started with `Start-ScheduledTask`) | CrashRecovery drill |
| Nightly backup task registration and a run | VERIFIED (started with `Start-ScheduledTask`) | BackupRestore drill |
| LAN mode listener, loopback-only mode | VERIFIED | Lan drill |
| Firewall rule creation (`firewall.ps1`) | **UNVERIFIED** | Needs an elevated PowerShell. Verified only: dry run text, non-elevated refusal, refusal on a Public network. |
| "At startup" task (`task-install.ps1 -AtStartup`) | **UNVERIFIED** | Needs Administrator and the Windows password. Verified only: dry run and the refusal without elevation. |
| Start after a real reboot, and the at-log-on trigger fired by a real log on | **UNVERIFIED** | Drills start the task with `Start-ScheduledTask`; a real reboot or sign-out is not done in an automated run. |
| Connection from a second LAN device, the printed shop-network URL | **UNVERIFIED** | No second device; this PC's only network is Public so `status.ps1` found no Private address to print. |
| Printing on a physical printer | **UNVERIFIED** | Print stylesheets exist and the print pages render; no printer was used. |
| 12-hour session expiry in real time | **UNVERIFIED** (logic VERIFIED) | The expiry is tested with short durations (unit tests and the e2e expiry test); a real 12 h wait was not done. |
| Excel files opened in desktop Excel | **UNVERIFIED** | Parsed programmatically in e2e; totals are formulas without cached values and show blank in viewers that do not calculate. |
| Interactive prompts of `install.ps1` typed by a person | **UNVERIFIED** | See finding 2 in section 3. |

### Manual checks for the owner

1. **Firewall rule** (Administrator PowerShell, shop network set to Private): run `powershell -NoProfile -ExecutionPolicy Bypass -File ops\windows\firewall.ps1`, then `Get-NetFirewallRule -DisplayName 'RINAAZ Dashboard (LAN)' | Get-NetFirewallPortFilter` shows TCP and your port, and `Get-NetFirewallRule -DisplayName 'RINAAZ Dashboard (LAN)'` shows Profile Private. Remove with `firewall.ps1 -Remove`.
2. **At-startup task**: in an Administrator PowerShell run `task-install.ps1 -AtStartup` (enter your Windows password), restart the PC without logging in to anything else, wait two minutes, then from another device or after logging in run `status.ps1`: it must show a healthy server whose process started at boot (`(Get-Process python).StartTime`).
3. **Real reboot**: install the default at-log-on task (`task-install.ps1`), restart Windows, log on, wait up to one minute, open `http://127.0.0.1:8000/` without running `start.ps1`; it must load. Then run `stop.ps1`, wait two minutes: it must stay stopped; restart Windows: it must be running again.
4. **Second device**: with LAN mode, the rule from check 1 and the PC's address from `status.ps1`, open `http://<address>:8000/` on a phone on the same Wi-Fi, log in as the assistant, create an order, and see it on the PC. Confirm the phone cannot connect when it uses mobile data (the router is not forwarding the port).
5. **Printer**: open an order, press Print order slip, choose the real printer with headers and footers off; repeat for a quotation and a customer statement. The slip and quotation must show no cost, margin or scrap, the business name must appear (set it under Settings > Business first).
6. **12-hour session**: log in, leave the browser idle until 12 hours have passed; the next action must show the re-login dialog and keep the page. (Alternatively set `RINAAZ_SESSION_HOURS=1` in `rinaaz.env`, restart, and check after one hour; restore the value.)
7. **Restore rehearsal on the real installation** (when no one is working): `restore.ps1` with no name, then `restore.ps1 -Name <newest backup>`, confirm the data and the `pre-restore-*` copy, as in docs/OPERATIONS.md section 7.
8. **Excel**: export Orders and Reports from the app and open them in Excel; check the totals row calculates.

## 5. Upgrade phases 0-2 (branch `claude/changes`, 2026-11-22)

Run on the development PC with temporary databases only. The installed copy in `%LOCALAPPDATA%\rew-dashboard`, its backups, scheduled tasks and the firewall were not touched.

| Check | Phase 0 baseline (before any change) | After phases 1 and 2 |
|---|---|---|
| `python -m pytest -q` (`backend/`) | 792 passed | **821 passed** (26 new migration/restore tests, 3 new Height/Width tests) |
| `npm run typecheck`, `npm run lint` | clean | clean |
| `npm test` (Vitest) | 499 passed (50 files) | **502 passed** (51 files) |
| `npm run build` | not run | built |
| `npm run e2e` (Playwright, Edge) | 15 passed, 1 failed | **16 passed** |

* The baseline e2e failure was `01-auth` "assistant: no owner navigation ...": it asserted that `/api/dashboard` had been requested right after the Dashboard heading appeared, so it raced the request (it passed when run alone, twice). The test now waits for the dashboard response. No product code was involved.
* Phase 1 evidence (`backend/tests/test_migrations.py`, frozen schema-3 SQL fixtures in `backend/tests/fixtures/`): v3 -> v4 loses no row and changes no total; a failing step rolls back and names itself; failure injected at each of steps 1-8 of the staged procedure leaves the live database logically identical (byte-identical for steps 1-5) with no staging or replaced folder left; rows that exist only in a write-ahead log survive preservation and replacement; a migration that drops rows or changes a total blocks the swap; a manifest that disagrees with its file blocks the swap; newer-than-program and unknown versions are refused; `migrate --dry-run` never changes the live file; the CLI `migrate` and `restore` of a v3 backup work end to end.
* Phase 2 evidence: height 72 x width 48 reaches the order as 72 / 48; swapping the two sizes gives identical weights and money; the old `side_a_in` / `side_b_in` names are refused; an estimate saved before the change keeps its stored values, converts with the mapping it always had and is flagged; the Excel orders export header is `Size H x W (in)`; the Excel golden vectors are unchanged.

**Operations drills** (run after the owner approved them, each in its own temporary home with a free port; the temporary scheduled tasks were removed afterwards and nothing was left running): `Test-BackupRestore` PASS (includes restore, `update.ps1` with its roll-back, diagnose redaction, the nightly backup task), `Test-Lifecycle` PASS, `Test-CrashRecovery` PASS on the second run (task relaunched a killed server in 17 s). The first crash-recovery run failed only the 'recovered within 120 s' check because the PC went to sleep during that wait (the run lasted from 22:59 to the next afternoon); the rerun was clean.

**Not covered by any drill yet:** `update.ps1` upgrading a real schema-3 installation (the drill's database is already at the current schema, so `migrate --yes` reports nothing to do); that path is covered by the unit tests (`test_migrations.py`) and still needs one rehearsal on a copy of the installed data. The payment-history reconstruction check of the specification (C.4) belongs to phase 3 and is not part of the staged validation yet.

## 6. Upgrade phase 3: order lifecycle and payments (branch `claude/changes`, 2026-11-23)

Temporary databases only; the installed copy, its backups, scheduled tasks and the firewall were not touched.

| Check | Before phase 3 | After phase 3 |
|---|---|---|
| `python -m pytest -q` (`backend/`) | 821 passed | **862 passed** (40 in `test_lifecycle.py`, 1 schema-shape test, existing tests updated only where a rule changed on purpose) |
| `npm run typecheck`, `npm run lint` | clean | clean |
| `npm test` (Vitest) | 502 passed (51 files) | **518 passed** (54 files) |
| `npm run build` | built | built |
| `npm run e2e` (Playwright, Edge) | 16 passed | **18 passed** (estimate -> confirm with advance -> start -> complete -> pay; cancel -> credit -> refund) |

Existing tests changed because a rule changed on purpose: schema version 5, eight payment modes, new keys in `payment_out` / `job_out` / the customer balance / the report summary, `status` may be `OPEN`, a second order from one estimate is refused (409), the route table and the worker permission matrix gained the new routes.

Evidence by requirement (all in `backend/tests/test_lifecycle.py` unless noted): status transition table (allowed and forbidden); confirm keeps the estimate unchanged and freezes a snapshot; one live order per estimate (service and index; cancel frees it); advance linked, capped at the estimate, excess is credit, never a receivable and not counted as billed; final bill from the actual weight with the advance still linked; a lower final bill turns the excess into credit; bill adjustment needs a note and survives later edits; cancel turns the advance into credit and nothing becomes income; refund is cash out, capped, voidable; forfeiture needs a reason and is the only income path; credit already refunded cannot be applied or voided; every in-place payment change writes an adjustment and the history reconstructs from `orig_*` (conservation checked); the guard trigger refuses a payment change without an adjustment; original values and the two history tables cannot be rewritten; legacy orders keep every figure (`legacy_totals` identical across the migration); the back-fill rebuilds history from the audit log and falls back (and says so) where it cannot; a migrated database has exactly the shape of a fresh one (`test_migrations.py`); idempotent confirm (replay, key required); a worker can start and complete but cannot cancel, adjust, refund or forfeit (`test_authorization.py` route and leak matrix, `test_lifecycle.py`).

**Not covered:** the back-fill and `update.ps1` have only run on synthetic data (frozen fixtures), not on a copy of the installed database; the operations drills were not re-run after phase 3; no screen has had a human review (screenshots were not taken). Editing the size or pieces of a pending order has an API and events but no screen yet (cancel and confirm again, or ask for the screen).

## 7. Upgrade phase 4: suppliers, expenses, workers and salaries, drawings (branch `claude/changes`, 2026-11-24)

Temporary databases only; the installed copy, its backups, scheduled tasks and the firewall were not touched.

| Check | Before phase 4 | After phase 4 |
|---|---|---|
| `python -m pytest -q` (`backend/`) | 862 passed | **935 passed** (new: `test_suppliers.py`, `test_expenses_ledger.py`, `test_salary.py`, `test_permissions.py`; existing tests updated only where a rule changed on purpose) |
| `npm run typecheck`, `npm run lint` | clean | clean |
| `npm test` (Vitest) | 518 passed (54 files) | **542 passed** (55 files; 17 new in `pages/ledgers.test.tsx`, plus the route and navigation tests) |
| `npm run build` | built | built |
| `npm run e2e` (Playwright, Edge) | 18 passed | **21 passed** (worker records an expense and sees entries only; supplier bill -> part payment -> advance applied; salary month -> bonus -> advance taken back -> paid) |

Existing tests changed because a rule changed on purpose: schema version 6 (the migration chain, the shape-parity test, the stored-version and "newer than the program" cases), the route table and the worker permission matrix (45 new routes; a worker may call 6 of them), and the leak set of keys a worker must never receive (extended with the phase 4 keys of the specification, C.13).

Evidence by requirement:
- **Capability layer** (`test_permissions.py`): every `/api` route declares exactly one tag and the route list is proven complete against the OpenAPI paths; every named capability exists; a worker holds expense entry and no finance capability; the phase 4 routes cannot fall back to "any logged-in user"; deactivating the account removes access.
- **Expenses** (`test_expenses_ledger.py`): 17 ordinary + 2 reserved categories; a worker creates and edits entries and receives no total, history, supplier or sensitive key (recursive key scan); a trigger refuses a payroll category on insert and update, also from raw SQL (S1); no table links expenses and salary (S2); every edit keeps before/after and revision 0, a no-op edit stores nothing, revisions cannot be rewritten; void is owner only with a reason; a late payment does not move the expense to another month; the amount cannot fall below what was paid; payroll-looking text warns and is listed (S7); a renamed built-in category does not return at restart.
- **Suppliers** (`test_suppliers.py`): duplicate names and invoices refused (a voided bill frees its number); bills take paise but not three decimals; part payments never exceed the bill; overdue; an advance is neither an expense nor stock; an allocation moves no cash and is limited by the advance, the bill and the supplier; voids refused while dependants live; the idempotency key is required and a replay writes once; every write is audited.
- **Salary ledger** (`test_salary.py`): generate is idempotent per worker and month (also unique in the database, S4); a raise applies from the next month and salary history is append-only; cost / payable / outstanding arithmetic to the paise; no salary payment, advance or recovery creates an expense, a recovery never changes the cost, a rogue payroll row smuggled in by raw SQL does not move the ledger (S3, S6); recovery and payment limits (S5); an unrecovered advance carries forward; a closed month is immutable and can only be closed when settled; voids keep the figures consistent (S8); owner drawings are never expenses.

**Not covered:** the screens were not reviewed by a person (no screenshots were taken); an expense cannot yet be linked to an order from the screen (the API accepts `job_id`); a supplier bill has a total only (lines, weights and stock arrive with the inventory phase); there is no screen to edit a worker's name or leaving date or a supplier's phone and place (the API has it); the operations drills were not re-run after phase 4; the migration has only run on synthetic frozen fixtures, not on a copy of the installed database.

## 8. Upgrade phases 5 to 9: inventory, material for orders, finance, receipts, acceptance (branch `claude/changes`, 2026-11-24)

Temporary databases only, except the rehearsal below (read-only). Nothing was pushed.

| Check | Before phase 5 | After phase 9 |
|---|---|---|
| `python -m pytest -q` (`backend/`) | 935 passed | **1012 passed** |
| `npm run typecheck`, `npm run lint` | clean | clean |
| `npm test` (Vitest) | 542 passed (55 files) | **566 passed** (59 files) |
| `npm run build` | built | built |
| `npm run e2e` (Playwright, Edge) | 21 passed | **23 passed** (stock -> issue beyond stock -> owner resolves -> finance reconciles; worker sees quantities only and attaches a receipt; recurring expenses) |
| Operations drills `Test-BackupRestore`, `Test-Lifecycle` | PASS (phases 0-2) | **PASS** (both, in their own temporary homes; `update.ps1` with its roll-back included) |

New backend tests: `test_inventory.py` (17), `test_jobcost.py` (24), `test_finance.py` (21), `test_attachments.py` (13), `test_acceptance.py` (2); the route table, worker matrix, schema-shape and version tests were extended for schemas 7 to 9 (the version assertions now follow `SCHEMA_VERSION`).

**Rehearsal on a copy of the installed database (read-only, dry run).** The installed database (schema 3: 4 orders, 3 payments, 2 customers) was upgraded in a disposable copy through all six steps (3->4 ... 8->9) with the program's own dry run, which opens the live file read-only. Result: every existing row kept, the legacy report totals identical, the only added rows were the 19 expense categories, 5 payment modes, the schema history and 2 payment-history adjustments rebuilt from the audit log; the live file's size and time stamp were unchanged afterwards. No unresolved payment history was reported. The real upgrade is `update.ps1` (it takes a verified backup first).

Evidence by requirement:
- **Stock** (`test_inventory.py`): the ledger is append-only and a trigger refuses stock below zero (also from raw SQL); weighted average to the paisa with the last unit clearing the remainder; landed cost shares freight exactly (largest remainder); lines must equal the bill total and are entered once; a kg-billed line; calculated weight by the plate formula and a measured weight kept; voiding a bill returns its sheets only while they are all in stock; opening stock priced and unpriced, finalized once and then frozen by triggers; priced units leave first, the rest stay unpriced; adjustments and counts need a reason; low-stock flags; a worker sees quantities only.
- **Material for orders** (`test_jobcost.py`): a worker can always issue, a shortage is recorded with no cost and the ledger never goes negative; offcut value = issued cost x weight / issued weight (half-up); an irregular unweighed offcut is 0 and provisional until the owner weighs it (then the closeout becomes final); impossible closeouts write nothing; 2 % plausibility flag; owner valuation leaves the item's quantity and value unchanged; reversals only while the cost is not final; a final closeout is frozen; damage is a direct cost counted once; reclassification is owner-only, dated in its own period, and scrap returns to stock only while unsold; the stock value equals the ledger plus the valuation events.
- **Finance** (`test_finance.py`): a scenario that touches every kind of money event (opening stock, a bill with freight, supplier payments and an advance with an allocation, orders with an offcut, a shortage, work in progress, a cancelled order with a refund and a forfeiture, salary with a bonus and a recovered advance, expenses, damage, drawings, scrap) reconciles to the paisa between the bridge and the cash flow over the whole range and over both halves of ten different splits; voids leave no trace; salary and bonus come only from the salary ledger; no figure is counted twice; a worker cannot reach any finance route; the existing report figures are unchanged.
- **Receipts and recurring** (`test_attachments.py`): the type comes from the bytes; the 3 MB limit is exact; a duplicate is refused; a file name can never be a path; the bytes are immutable and the backup carries them; a worker can attach, only the owner removes; the button creates one entry per template and month, never after a void, and never by itself.
- **Acceptance** (`test_acceptance.py`): the populated database is backed up and restored through the staged procedure over a different database and gives identical statements, cash flow, balances and stock; the oldest fixture upgrades to the current schema with every table present, the integrity check clean and no foreign-key violation.

**Not covered:** no person has looked at the new screens (no screenshots were taken); the real `update.ps1` has not been run against the installed copy (only its dry run); Excel exports of the finance reports and of stock do not exist yet; material can be issued only to pending or in-progress orders; the conservative scrap-to-stock rule may refuse a valid case; a shortage resolution cannot be reversed after the order's cost is final; the specification's deferred items (DF-1 to DF-7) are still deferred; the bill-rounding rule (UD-1) and the meaning of old estimates (UD-2) still need the owner's answer.

**The real upgrade (2026-11-24, with the owner's go-ahead).** `ops\windows\update.ps1` was run on the installed copy (`%LOCALAPPDATA%\rew-dashboard`): safety backup, build, stop, deploy, then the staged database upgrade from schema 3 to 9 (6 steps), start, health check: **succeeded**, version 88c3658 -> 4eb06a1, no roll-back. Checked afterwards against the pre-upgrade copy: legacy report totals identical, every old table has the same row count except the 5 payment modes added by design, integrity check ok, no foreign-key violation, server healthy at schema 9. The previous program is kept in `app.previous\`, the pre-upgrade database in `backups\pre-restore-20261124-162024.db` and `data\replaced-20261124-162024`. No screen of the upgraded installation has been looked at by a person yet.

## 9. Safety net, removal of mistakes and the final check (branch `claude/changes`, 2026-11-24)

Added after section 8: schema 10 (estimate soft-delete), the Safety check and automatic backup after changes, removal of estimates, customers, empty salary months and restoring a voided expense, `docs/IF_SOMETHING_GOES_WRONG.md`. Then every suite and drill was run again on the final tree. Temporary databases only; nothing was pushed.

| Check | Result |
|---|---|
| `python -m pytest -q` (`backend/`) | **1029 passed** |
| `npm run typecheck`, `npm run lint` | clean |
| `npm test` (Vitest) | **572 passed** (60 files) |
| `npm run build` | built |
| `npm run e2e` (Playwright, Edge, real backend) | **26 passed** (incl. `12-safety` and the new `13-sweep`) |
| Drills `Test-BackupRestore`, `Test-Lifecycle`, `Test-CrashRecovery`, `Test-Lan` | **PASS** (all four; Test-Lan skipped its firewall-rule and second-device checks, which need administrator rights and another device) |

**The sweep (`13-sweep.e2e.ts`).** It creates every kind of data (stock and a supplier bill with freight, payments and an applied advance, a finished order with an offcut, an order with a stock shortage, a waiting order, an expense with a receipt, a recurring entry, a worker with salary, a drawing, a scrap sale), then opens about 40 screens as the owner (all tabs of Inventory and Finance, the print views, a phone-sized window) and as a worker (permitted screens open; owner screens say "Owner only"; owner links absent from the menu). A screen fails if it lacks its heading or the browser reports a console error, an uncaught exception or an API answer of 400 or more. The screenshots were looked at once by the author: no visual fault found.

**Observed and explained:** an advance larger than the estimate is held only up to the estimate and the rest becomes customer credit (D-28), so a Payments table can show less than the advance that was typed.

**Not covered:** no person other than the author has looked at the screens; Excel export of finance and stock does not exist; a deleted order or voided payment cannot be restored (enter again); material can be issued only to pending or in-progress orders; the Test-Lan firewall and second-device checks were not run; the deferred items DF-1 to DF-7 stay deferred; bill rounding (UD-1) and the meaning of old estimates (UD-2) need the owner's answer. The installed copy is still at schema 9 until `update.ps1` is run on it.

**Found by the final check, and fixed.** Running `update.ps1` on a practice copy that was already at schema 9 failed at the database step ("row counts changed during migration: schema_migrations 1 -> 2") and rolled back cleanly. Cause: the history row each step records was not counted as allowed growth, and every earlier test and drill upgraded from schema 3, which has no history table. Fix: `migrations.allowed_growth` allows one `schema_migrations` row per step; regression test `test_staged_upgrade_of_a_database_that_already_has_a_migration_history` (fails without the fix). After the fix: backend **1030 passed**, the practice copy upgraded 9 -> 10 and is healthy (version 0be493a). The installed copy had not been updated at that point.

## 10. The owner's requested changes (branch `claude/changes`, 2026-11-25)

Bill adjustment moved to a last step on the finished order (D-56), plain wording on the estimate and order screens (D-57), and marking a worker as left (D-58). Temporary databases only; nothing was pushed.

| Check | Result |
|---|---|
| `python -m pytest -q` (`backend/`) | **1036 passed** (new: `test_bill_adjustment.py` 5, worker-left test in `test_salary.py`; the route table and worker matrix list `POST /jobs/{id}/adjust-bill`) |
| `npm run typecheck`, `npm run lint` | clean |
| `npm test` (Vitest) | **578 passed** (61 files; new: adjustment dialog and button tests, `workers/left.test.tsx`) |
| `npm run e2e` (Playwright, Edge, real backend) | **28 passed** (new `14-changes`: the Complete step has no discount field and the finished order's discount works with its reason; a worker is marked as left, hidden, shown on request and brought back) |

**Not covered:** the Excel export headers and the owner-only Inventory and Finance screens keep their old words; a worker cannot be erased (their pay history is append-only and part of the accounts), only marked as left; the operations drills were not re-run (no operations script changed); no person other than the author has looked at the new dialogs.
