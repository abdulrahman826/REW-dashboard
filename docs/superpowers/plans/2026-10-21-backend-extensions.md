# Backend Extensions Implementation Plan (Plan 2A)

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax.

**Goal:** Extend the tested Plan-1 backend with every capability the complete dashboard and the operations plan need: settings, users, customers, payments with credit/void, richer orders, estimates v2, scrap sales, reports/dashboard v2, Excel exports, audit viewer, login throttling and session expiry, backups/restore, and static serving of the built frontend.

**Architecture:** Same FastAPI + SQLite + SQLAlchemy backend. `api.py` is first split into a package of routers. All arithmetic stays in `calc.py`; money rules stay in services. The contract is `docs/API.md` (read it fully before any task: it is binding). Decisions are `docs/DECISIONS.md` (binding).

**Tech Stack:** Python 3.12, FastAPI, SQLAlchemy 2, SQLite (WAL), openpyxl (Excel), pytest, httpx.

## Global Constraints
- Baseline: 144 passing tests in `backend/`. Existing tests may be **changed only where `docs/DECISIONS.md` deliberately changes behaviour** (D-1..D-12); every such change must be listed in the task report with the reason. No other test may be weakened or deleted.
- Python: `C:/Users/<user>/.venvs/rew-dashboard/Scripts/python.exe`; run tests from `backend/` with `-m pytest -q`. Tests create databases only under pytest `tmp_path`; **never** create `.db` files inside the repo (it lives in OneDrive).
- Money: integer paise in storage and `*_paise` fields; decimals via `decimal.Decimal`; no floats in calculations.
- Owner-only fields never appear in any assistant response (see docs/API.md header). Every new route must be added to the route table in `tests/test_authorization.py` (the route-completeness test fails otherwise) and covered for anonymous/assistant/owner.
- Every write records an `audit_log` row; services never commit; the API `db()` dependency commits (`scope="function"`).
- Business rules are fixed by DECISIONS.md. Do not invent others. Rounding: half-up to whole rupees (provisional). `calc.py` formulas and golden vectors must not change.
- Public repo: no real names, phones, secrets, databases, or workbook data in code, tests or docs. Test customers are "Test Customer A", "B", ...
- Commits: one per task, message as given, final body line `Co-Authored-By: Claude <model> <noreply@anthropic.com>` with the implementing model's name. Never push.

## File Structure (after Task 1)
```
backend/rinaaz/
  config.py            env/paths (Task 2)
  calc.py db.py models.py security.py       (existing; models/db extended)
  services.py          orders, estimates (existing; extended)
  customers.py payments.py scrap.py users.py settings_store.py audit_view.py
  reports.py exports.py backup.py logging_setup.py throttle.py
  cli.py main.py
  api/__init__.py      create_app(), router registration
  api/deps.py          db session, current_user, owner_only, guarded, clock, role helpers
  api/schemas.py       pydantic request models
  api/serializers.py   job_out, payment_out, ... (role-aware masking lives here only)
  api/{auth,settings,users,customers,jobs,payments,estimates,scrap,reports,exports,audit,backups,dashboard,static}.py
backend/tests/ ... one test module per new module/router
```

---

### Task 1: Split `api.py` into a package (no behaviour change)

**Files:** Create `backend/rinaaz/api/` package as above (`__init__.py`, `deps.py`, `schemas.py`, `serializers.py`, and one router module per current route group: `auth, jobs, payments, estimates, reports, customers, reference`); delete `backend/rinaaz/api.py`; keep `from rinaaz.api import create_app` working. Tests: unchanged existing tests must pass untouched.

**Interfaces:**
- Produces: `create_app(database_url, secret_key, **options) -> FastAPI` (options default so existing calls work); `deps.get_db`, `deps.current_user`, `deps.owner_only`, `deps.guarded`; `serializers.job_out(session, job, user)`, `serializers.mask_estimate(user, inputs, results)`; routers use `Depends` on these, reading `request.app.state` (`session_factory`, `engine`, `clock`).

- [ ] Step 1: Run the suite; record 144 passed. Step 2: move code route group by route group keeping all URLs, status codes, masking and the `scope="function"` db dependency; Step 3: rerun the suite after each router moves; Step 4: commit "refactor: split api into routers (no behaviour change)". Acceptance: 144 passed, `git diff --stat` shows `api.py` removed and no test file changed.

### Task 2: Schema foundation, config and settings store

**Files:** Modify `models.py`, `db.py`; create `config.py`, `settings_store.py`; tests `tests/test_schema.py`, `tests/test_settings_store.py`, `tests/test_config.py`.

**Interfaces:**
- Models added/changed: `Meta(key PK, value)`; `Setting(key PK, value)`; `User.created_at`; `Customer.merged_into_id (FK customers.id, nullable)`; `Payment.voided_at, void_reason, voided_by (FK users.id)`; `Job.rates_source ('entered'|'default', default 'entered', CHECK)`; `PaymentMode.active (bool default True)`; `ScrapSale(id, sold_on Date, weight_kg DecStr, amount_paise Integer CHECK >0 and %100=0, buyer, note, created_by FK, created_at, voided_at, void_reason, voided_by)`.
- `db.SCHEMA_VERSION = 2`; `init_db(engine)` creates tables, writes `meta.schema_version`, seeds as before, and raises `SchemaMismatch(found, expected)` if an existing database has a different/missing version (message tells the operator to restore a matching backup or contact the maintainer).
- `settings_store.get(s, key, default=None)`, `set(s, user, key, value)` (audits entity `setting`, before/after), `get_all(s)`; known keys: `business_name, business_address, business_phone, quote_footer, default_sheet_cost_per_kg, default_scrap_per_kg`; numeric keys validated as Decimal >= 0 (ValueError otherwise). Density is not a setting: it stays `Material.density` (`settings_store.get_density/set_density` with audit, must be > 0 and <= 100).
- `config.load_config(environ=os.environ) -> Config` dataclass with `db_url (required), secret (required, >= 32 chars), session_hours=12, backup_dir, backup_copy_dir (optional), log_dir, frontend_dist (optional), bind_host='127.0.0.1', port=8000`; defaults for dirs live under `%LOCALAPPDATA%\rew-dashboard\{backups,logs}` (derived from `LOCALAPPDATA`, never from the repo); raises `ConfigError` with a clear message for missing/invalid values.

- [ ] Write failing tests first: schema version written; mismatch raises `SchemaMismatch`; fresh DB has all new columns/tables and constraints (rates_source check, scrap amount whole rupees); settings set/get/audit; numeric validation; config required/invalid/default cases using a plain dict. Then implement; run the full suite (all 144 + new pass). Commit "feat: schema v2, config module and settings store".

### Task 3: Settings, reference, users and password API

**Files:** `api/settings.py`, `api/users.py`, `api/auth.py` (password), `users.py` service; tests `tests/test_settings_api.py`, `tests/test_users_api.py`.

**Interfaces:** endpoints exactly as docs/API.md sections "Auth and session" (password, health) and "Reference data and settings". `users.create_user/set_active/set_password/change_own_password` services (scrypt via `security`), rules: username unique, 3-64 chars; password >= 8; cannot deactivate yourself or the last active owner; deactivated user's existing session stops working at the next request. Every change audited (entity `user`, never logging password material). `GET /reference` includes `rates_configured` (true when both default rates are set; no values for assistants).

- [ ] Tests (write first): owner GET/PUT settings, partial update, invalid number 422, audit rows per changed key, assistant 403 on every settings/users write and on `GET /settings`; `GET /reference` for both roles contains no rate values; thickness add/duplicate(409)/delete; payment-mode add/rename/deactivate and the deactivated mode disappears from `/reference` but old payments still resolve its name; density change visible in `/reference` and used as the default by `POST /jobs`; users CRUD rules above; own-password change (wrong current -> 422), old password then fails to log in and the new one works; health endpoint needs no cookie and returns no data. Add all routes to the authorization route table. Commit "feat: settings, reference data, users and password API".

### Task 4: Payments, credit, void and detach semantics

**Files:** create `payments.py` (move payment logic out of `services.py`, keeping `services.add_payment`, `settle_oldest_first`, `paid_paise`, `job_status`, `customer_balance`, `dues` importable as thin re-exports so old tests keep working), `api/payments.py`; tests `tests/test_payments_v2.py` plus justified edits to `tests/test_services.py`, `tests/test_business_rules.py`, `tests/test_api.py`, `tests/test_authorization.py`, `tests/test_final_review.py`.

**Interfaces (services; all raise `ValueError`/`NotFound` before writing):**
- `add_payment(s, user, *, customer_id, paid_on, amount_rupees, job_id=None, mode_id=None, note=None) -> list[Payment]` (now returns a list): with `job_id` the linked part is `min(amount, owed)`; any excess becomes a second row `job_id=None` (credit) with the same date/mode and note `"credit from overpayment"`; if the order owes 0, the whole amount is credit.
- `settle_oldest_first(...) -> list[Payment]` unchanged semantics; remainder credit.
- `void_payment(s, user, payment_id, reason)` (reason required; already-voided -> ValueError); audited before/after.
- `apply_credit(s, user, customer_id) -> list[Payment]`: take the customer's credit rows oldest first and allocate them to the oldest open orders by **splitting** rows (reduce/void-free: reduce the credit row's amount and create a linked row with the same paid_on/mode), never changing the total collected; returns the new linked payments; no-op (empty list) when nothing to apply. Each created/changed row audited.
- All sums (`paid_paise`, balances, reports) exclude `voided_at IS NOT NULL`.
- `customer_balance(s, cid) -> {invoiced_paise, collected_paise, outstanding_paise (sum of per-order owed, floor 0), credit_paise (sum of unlinked non-voided payments)}`; `dues(s, limit, offset)` per docs/API.md with `oldest_due_date`, `open_orders`, totals.
- `soft_delete_job` now detaches the order's non-voided payments (`job_id=None`, audited per payment, note appended `"order #N deleted"`) -> they become credit.
- `list_payments(s, *, customer_id, job_id, start, end, include_voided, limit, offset)`.

**Behaviour changes to existing tests (justify each in the report):** the overpayment/credit/R4 characterization tests now expect gross outstanding and separate credit (D-3), e.g. after a 2000 payment on a 1450 order: order PAID, credit 55000 paise, new 1450 order DUE, outstanding 145000 and credit 55000 (not netted); deleting a paid order leaves its payments as credit with `job_id None` (D-4); `add_payment` returns a list.

- [ ] Tests first (new file) covering: exact cap/split numbers; zero-owed target; apply_credit across two orders with exact paise and conservation (collected total unchanged before/after); apply_credit idempotent; void excluded from status/balances/reports; void audit; void of detached payment; delete order detaches and audits each payment; payments list filters/paging/voided flag; API: `POST /payments` response `{payments, credit_created_paise}`, `GET /payments`, `POST /payments/{id}/void` (owner only, 403 assistant), `POST /customers/{id}/apply-credit` (both roles), `GET /dues` shape and totals; assistant payload has no owner-only keys. Implement; full suite green; commit "feat: payments v2 - credit, void, detach, dues totals".

### Task 5: Customers API (list, detail, edit, merge)

**Files:** create `customers.py`, `api/customers.py`; tests `tests/test_customers_v2.py`.

**Interfaces:** `list_customers(s, q, limit, offset)` (excludes merged; sorted by name; includes balances using grouped queries, no per-row query loops), `get_customer_detail(s, id)`, `update_customer(s, user, id, *, name=None, phone=None, place=None, notes=None)` (name normalised like `customer_key`; duplicate key -> `Conflict` -> 409 "a customer with this name exists - merge instead"; audited with before/after only for changed fields), `merge_customers(s, user, source_id, into_id)` (reject same id, merged-away, or missing; moves `jobs`, `payments`, `estimates`; sets `source.merged_into_id` and renames the source's `name_key` to `"{key}#merged{id}"` to free the key; one audit row on the target with counts and one on the source; atomic). Existing `save_customer` and `POST /customers` stay.

- [ ] Tests first: list search/paging/hidden merged, balances correct for a mix of paid/partial/credit customers; detail contents; patch contact fields audited; patch to an existing name -> 409 and nothing changed; merge moves everything with exact counts, balances after = sum of before (invoiced, collected, credit conserved), source hidden from list and from search, source id still resolvable only by owner detail with `merged_into`, merge twice/into self/into merged rejected, merge audit rows, assistant 403 on merge; a name freed by merge can be created again. Commit "feat: customers API - detail, edit, merge".

### Task 6: Orders API v2

**Files:** modify `services.py`, `api/jobs.py`, `api/serializers.py`, `api/schemas.py`; tests `tests/test_orders_v2.py`.

**Interfaces:**
- `create_job(..., sheet_cost_per_kg=None, scrap_per_kg=None, ...)`: when either rate is `None` both come from `settings_store` defaults (`ValueError("default rates have not been set by the owner")` if missing) and `rates_source='default'`; otherwise `'entered'`. `update_job` setting any rate sets `'entered'`; a PATCH that does not touch rates keeps the source. `update_extra_cutting(s, user, job_id, *, order_date=None, amount_rupees=None, payment_mode_id=None, notes=None)`.
- `list_jobs(s, *, q, status, start, end, customer_id, kind, rates_source, sort, order, limit, offset) -> (rows, total)` with SQL filtering and a single grouped payments subquery (no per-row queries); `q` matches customer `name_key` contains or `order_no ==` digits; stable sort with `id` tie-break; limit 1..1000.
- `prefill_rates(s)` -> last owner-entered rates (from the newest non-deleted job with `rates_source='entered'`), else settings defaults, else nulls.
- `job_out` per docs/API.md (adds `paid_paise, due_paise, estimate_id, created_at`; owner adds `margin, est_scrap_value, excel_profit, rates_source`; the legacy `profit` key is replaced by `excel_profit`), `GET /jobs/{id}` includes payments, `GET /jobs/{id}/history` (owner) returns audit rows for the job, `GET /jobs/prefill` (owner).
- Assistant: any of `sheet_cost_per_kg, scrap_per_kg, density` in `POST /jobs`, `POST /calc/order` or PATCH -> 403.

- [ ] Tests first: default-rates path (flag, numbers equal calc with the default rates), missing defaults 422, owner-entered flag, PATCH rates flips flag, assistant 403 on owner-only fields and masked responses, list filters (each alone and combined) with exact totals, paging stability with 120 rows, status filter correctness with partial payment, `q` by order number and name, sort options, rates_source filter owner-only (assistant 403), history endpoint (create/update/delete sequence, owner only), prefill sources, extra-cutting edit audited, delete detaches payments (API level). Update existing tests that referenced `profit` in job responses (justify). Commit "feat: orders v2 - search, paging, default rates, history, prefill".

### Task 7: Estimates v2

**Files:** modify `services.py`, `api/estimates.py`, `serializers.py`; tests `tests/test_estimates_v2.py`.

**Interfaces:** `EstimateIn` per docs/API.md (rates and density optional, owner-only; omitted rates -> defaults, `ValueError` if unset); `estimate_out` with `customer`, `note`, `converted_order_no` (lowest order_no of a live job with this `estimate_id`); `list_estimates(s, q, limit, offset)`; `order_draft(s, estimate_id)`; assistant masking of `inputs` (drop `sheet_cost_per_kg, scrap_per_kg, density`) and `results` (keep `total_weight_kg, usable_weight_kg, loss_weight_kg, sell_value`); calc endpoint outputs renamed per API.md (`est_scrap_value`, `margin_incl_est_scrap`).

- [ ] Tests first: owner full outputs vs golden vector; assistant masked on calc, create, get, list (recursive key scan); assistant sending owner-only inputs 403; defaults path; list/search/paging/converted flag after creating an order with `estimate_id`; draft contents (weight not included as measured; `forecast_weight_kg` = usable weight); converting twice allowed (two orders) and flagged with the lowest order number; unknown estimate 404. Commit "feat: estimates v2 - defaults, masking, list, order draft".

### Task 8: Scrap sales and reporting v2

**Files:** create `scrap.py`, `api/scrap.py`; modify `reports.py`, `api/reports.py`, `api/dashboard.py`; tests `tests/test_scrap.py`, `tests/test_reports_v2.py`, `tests/test_dashboard.py`.

**Interfaces:** scrap sales service (record, void with reason, list) all audited and owner-only; reports exactly per docs/API.md: `summary`, `series(granularity)`, `daily`, `dashboard(owner|assistant)`. Definitions (D-1, D-2): `billed` = sum of live order amounts by `order_date`; `collected` = sum of non-voided payments by `paid_on`; `outstanding_now`/`credit_now` over all time (not period); `margin` = sum over live orders in the period of `profit - scrap_value` (extra cutting: amount); `est_unsold_scrap_value` = sum of `scrap_value`; `scrap_on_hand_kg` = sum of positive `waste_kg` (all time) minus non-voided scrap weight sold (floored at 0); `profit = margin + scrap sold amount in period (rupees)`. `series` zero-fills every period, week = 7 days from `start`, month = calendar month. All aggregation uses grouped queries or one pass over the period's rows - no per-order queries.

- [ ] Tests first: reconciliation tests that build a mixed data set (cut and extra-cutting orders, full/partial/credit payments, a voided payment, a deleted order with payments, scrap sales in and out of range, a voided scrap sale) and assert every summary number against hand-computed expectations, and that `sum(series.billed) == summary.billed`, `sum(series.collected) == summary.collected`, `sum(series.profit) == summary.profit`; collected counts a payment on a different day than its order; unpaid bills never raise `collected`; unsold scrap never raises `profit`; unsold scrap raises `est_unsold_scrap_value` only; empty period returns zeros; boundaries (`end` exclusive); `daily` contains exactly that day's orders/payments/scrap; dashboard owner shape vs assistant shape with a recursive forbidden-key scan; assistant 403 on reports and scrap routes. Commit "feat: scrap sales, reports v2 and dashboard".

### Task 9: Excel exports

**Files:** create `exports.py`, `api/exports.py`; add `openpyxl` to `requirements.txt` pinned to the installed version; tests `tests/test_exports.py`.

**Interfaces:** functions return `bytes` of an `.xlsx` built with openpyxl: orders, dues, payments, report (period + series), customer statement. Sheet titles, bold header, frozen header row, column widths, numeric cells (rupees as numbers with `#,##0.00` format; weights `0.000`), dates as real dates, a totals row with SUM formulas for money columns. Owner-only (403 otherwise) with correct content type and `Content-Disposition: attachment; filename="<name>-YYYYMMDD.xlsx"` (ASCII only).

- [ ] Tests first: build a data set, request each export, open the bytes with `openpyxl.load_workbook`, and assert headers, row counts, exact numeric values (equal to `/jobs`, `/dues`, `/payments`, `/reports/series` JSON), that voided payments are marked, that filters apply, that no cell is text where a number belongs, that formulas in totals evaluate to the same sums (recompute in Python), assistant 403, anonymous 401. Commit "feat: Excel exports".

### Task 10: Audit viewer, health, login throttle, session expiry, logging

**Files:** create `audit_view.py`, `throttle.py`, `logging_setup.py`, `api/audit.py`; modify `api/auth.py`, `api/deps.py`, `api/__init__.py`; tests `tests/test_audit_api.py`, `tests/test_throttle.py`, `tests/test_session.py`.

**Interfaces:** audit listing per docs/API.md with `changes` computed from before/after (only changed fields; sensitive keys never present because audit never stores them); `throttle.LoginThrottle(limit=5, window_s=600, clock)` keyed by `(username.lower(), client_ip)`; 429 with `Retry-After` while locked; success clears; unknown usernames take the same path and still run a dummy password verification (timing parity); `create_app(..., session_hours=12, clock=time.time)` stores `iat` at login, rejects (401) a session older than `session_hours`, sets cookie `max_age` accordingly, `GET /me` returns `expires_at`; `logging_setup.setup(log_dir)` configures a rotating file handler (1 MB x 5) for logger `rinaaz` and logs login success/failure, throttle lockouts, and 5xx errors without passwords, cookies or request bodies.

- [ ] Tests first: audit filters/paging/order, `changes` content for job update, owner-only; throttle locks on the 5th failure for that user+IP only, expires after the window (fake clock), success resets, other users unaffected, 429 body generic; session valid just before expiry and 401 just after (fake clock), deactivated user's cookie stops working, `expires_at` correct; log file contains a failure line and contains neither the password nor the cookie. Commit "feat: audit viewer, login throttle, session expiry, logging".

### Task 11: Backups and offline restore

**Files:** create `backup.py`, `api/backups.py`; modify `cli.py`; tests `tests/test_backup.py`.

**Interfaces:** `backup.create_backup(db_path, backup_dir, copy_dir=None, now=None) -> BackupInfo` uses `sqlite3.Connection.backup` (safe with WAL and a live app), writes `rinaaz-YYYYmmdd-HHMMSS.db` plus `.json` manifest `{created_at, size_bytes, sha256, schema_version, verified}` after `PRAGMA integrity_check == ok` and a schema-version read; optional copy to `copy_dir`; `list_backups`, `verify_backup(path)`, `prune(backup_dir, keep_daily=30, keep_monthly=12)` (never deletes the newest backup, never touches non-backup files); `restore_backup(backup_path, db_path, backup_dir)`: refuses if the backup fails verification or its schema version differs, refuses if another process holds the database (attempt `BEGIN EXCLUSIVE` with timeout and report "stop the application first"), copies the current DB to `pre-restore-<ts>.db` in `backup_dir`, writes the restored file to a temp name next to the target and `os.replace`s it, deletes stale `-wal/-shm`, re-verifies the result. CLI: `python -m rinaaz.cli backup | list-backups | verify-backup NAME | restore NAME --yes | prune`; all print one clear line per outcome and exit non-zero on failure. API: `GET /backups`, `POST /backups` (audited entity `backup`), `GET /backups/{name}/download` (rejects path traversal; names must match `^rinaaz-\d{8}-\d{6}\.db$`).

- [ ] Tests first: backup of a database with data opens and equals the source rows; backup while a writer connection is open; corrupted backup fails verify and cannot be restored; **restore round trip**: create data, backup, mutate/delete data, restore, rows equal the backup state and the app (`create_app`) starts and serves `/api/health` and `/api/jobs`; restore refuses when the DB is locked; pre-restore copy exists; schema mismatch refused; prune keeps newest + monthly firsts and leaves foreign files; traversal names 404/422; assistant 403; CLI exit codes. Commit "feat: backups, verification and offline restore".

### Task 12: Serve the built frontend

**Files:** create `api/static.py`; modify `api/__init__.py`, `main.py`; tests `tests/test_static.py`.

**Interfaces:** when `frontend_dist` exists: `/assets/*` immutable-cache static files, `/` and any non-`/api` path returns `index.html` (no-cache) so client-side routes work on refresh; path traversal impossible; `/api/<unknown>` -> JSON 404; when the dist folder is missing the root returns a small plain page "Frontend not built - run npm run build" with status 503 (API still works); security headers on HTML: `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: same-origin`. `main.py` builds the app from `config.load_config()` (`RINAAZ_DB`, `RINAAZ_SECRET` required) and configures logging.

- [ ] Tests first with a temporary fake dist folder: index served at `/` and at `/orders/12`, assets served with cache header, traversal attempts (`/..%2f..%2f`) not escaping, API 404 stays JSON, missing-dist 503, headers present, `main.py` import fails clearly without env. Commit "feat: serve built frontend with SPA fallback".

---

## Completion check for Plan 2A
Full suite green (`python -m pytest -q`), `docs/API.md` matches the implemented routes (a test compares the route list in `app.openapi()` with the route table in the authorization tests; update docs if any deviation was necessary and list it), no `.db` or secret tracked, `git grep` for real names clean.
