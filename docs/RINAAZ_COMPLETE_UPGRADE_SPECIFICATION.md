# RINAAZ - Complete Workshop Management System Upgrade: audit and functional specification

Status: **proposal for review (revision 2, after the owner's review). Nothing described as "proposed" exists in the application.**
This document was produced by reading the repository, the documentation and (read-only) the database structure of the existing installation. No application code, database, backup or configuration was changed, no migration was run, nothing was committed or pushed.

**How to read the labels in this document**

| Label | Meaning |
|---|---|
| **Confirmed rule** | stated or approved by the owner; not reopened (full list in H.1) |
| **Recommended default** | the engineer's proposal, safe to implement as written; the owner may override later (H.2) |
| **Deferred** | deliberately not built in the first release, with the limitation stated (H.3) |
| **Unresolved decision** | genuinely needs the owner (H.4) |

**Revision 2 summary.** Sections changed: expense permissions (a separate `expenses.write` capability, C.13, E, G); salary ledger as the only source of salary expense with database-level guards (C.7, C.8, D.6); offcut measurement, weight basis, irregular shapes and valuation snapshot (C.5, D.4); stock shortage reconciliation with immutable shortage records and resolution events (C.5, D.4); staged, verified restore and migration safety with WAL handling (F.1, F.1a); supplier advances (C.6, D.5); scrap/offcut classification and audited reclassification (C.5, D.4); cancelled-order advances (D.2); immutable payment-adjustment records and reconstruction tests (C.4, G); terminology and scope limits (D.1, D.7); worked example re-verified and extended (D.8, D.9); decisions reorganised (H).

**Scope limit (read before relying on any figure).** The report this system produces is an **operating profit statement for the owner's management use**. It is **not** audited accounts and does **not** implement statutory accounting, GST or other tax accounting, depreciation of machines, accruals for items not entered, bad-debt provisions, inventory impairment beyond recorded damage/adjustments, or double-entry bookkeeping. A chartered accountant's treatment may differ.

Baseline inspected

| Item | Value |
|---|---|
| Repository / branch | the RINAAZ repository checkout, branch `feat/backend-plan-1` |
| Commit | `88c3658` ("docs+test: finalize rounding, profit basis, scrap sales and printout header rules") |
| Working tree | one untracked file, `backend/tests/test_deleted_orders_cash.py` (6 regression tests written in an earlier session, not yet committed). No modified tracked file. |
| Database engine / location | SQLite single file, WAL mode, foreign keys ON. Installed copy: `%LOCALAPPDATA%\rew-dashboard\data\rinaaz.db`. Opened read-only for this audit (structure and reference rows only; no customer, order or payment content was read or quoted). |
| Schema version | `3` (`backend/rinaaz/db.py`, `SCHEMA_VERSION`). The installed database is at version 3 and has 13 tables. |
| Tests defined | 538 backend test functions in 35 files; about 450 frontend unit tests; 8 end-to-end spec files (Playwright, Edge). **They were not executed during this audit.** The last recorded runs are in `docs/VERIFICATION.md` (an earlier commit). |
| Backups | Verified online backups (SQLite backup API) with manifest, `backup.ps1`, optional nightly task (not installed on the laptop), `update.ps1` takes a safety backup first. |

---------------------------------------------------------------------------------------------------

## A. Existing application audit

### A.1 Architecture

| Layer | Technology | Where |
|---|---|---|
| Web API | Python 3.12, FastAPI, SQLAlchemy 2, pydantic, signed-cookie sessions | `backend/rinaaz/` (about 4,100 lines), routers in `backend/rinaaz/api/` |
| Data | SQLite, one file; decimals stored as TEXT (`DecStr`), money as integer paise, bills in whole rupees | `models.py`, `db.py` |
| Business logic | Plain modules, callers own the transaction, every write adds an audit row | `services.py` (orders, estimates), `payments.py`, `customers.py`, `scrap.py`, `reports.py`, `calc.py` (pure maths), `settings_store.py`, `users.py` |
| Web pages | React 18, TypeScript, Vite, TanStack Query, Recharts | `frontend/src/` |
| Operations | Windows PowerShell scripts: install, start, stop, status, backup, restore, update, scheduled tasks, firewall (LAN is off by default, binds `127.0.0.1`) | `ops/windows/` |
| Docs | `docs/DECISIONS.md` (binding rules D-1..D-22, provisional P-1..P-4), `API.md`, `OPERATIONS.md`, `USER_GUIDE.md`, `VERIFICATION.md` | `docs/` |

Cross-cutting mechanisms that already exist and must be reused, not replaced:

* **Soft void / soft delete with reason + audit** (payments, scrap sales, orders). No API path hard-deletes orders, payments, customers or scrap sales (pinned by `test_deleted_orders_cash.py`).
* **Audit log** (`audit_log`: user, entity, entity_id, action, before JSON, after JSON) written by `services.audit` for every write; owner-only viewer.
* **Idempotency keys** for money-creating POSTs (`api/idempotency.py`, table `idempotency_keys`, 24 h); the web client sends them (`frontend/src/lib/idempotency.ts`). A request **without** the header is not protected (see A.12).
* **Write lock before money reads** (`payments._write_lock`).
* **Role masking in one place** (`api/serializers.py`, `api/deps.py`) and a **route-completeness test** (`test_authorization.py`) that fails when an API route has no role expectation.
* **Login throttle, 12-hour absolute sessions, credential versioning** to end old sessions.

### A.2 Current modules (user-visible)

Dashboard, Orders (list, form with live calculation, detail, order slip), Estimates (estimator, saved estimates, quotation print, "turn into order"), Customers (balances, statement, merge), Payments & Dues (record, apply credit, void), Reports (owner), Scrap sales (owner), Settings (business header, density, default rates, thickness list, payment modes, users), Backups, Audit log, Account. Navigation is a flat list in `frontend/src/components/Nav.tsx` with an `ownerOnly` flag per item.

### A.3 Database schema (version 3, from `models.py` and the installed database)

| Table | Purpose | Important facts |
|---|---|---|
| `meta` | `schema_version` and the write-lock row | key/value |
| `idempotency_keys` | replay of finished money POSTs | |
| `settings` | business header text, default sheet cost per kg, default scrap per kg | key/value |
| `users` | login accounts | `role` CHECK `owner` / `assistant`; `credential_version` |
| `customers` | | `name_key` unique, `merged_into_id` |
| `materials` | **one row**, "Steel", density 8.2 (owner decision) | `default_density()` = first row; the settings screen edits that single value |
| `thickness_options` | pick-list of mm values | hard-deletable reference data; orders store the number, not an FK |
| `payment_modes` | seeded Phone Pay, Google Pay, Cash | owner can add, rename, deactivate (never deleted) |
| `estimates` | quotation snapshot | `inputs` JSON (`pieces`, `side_a_in`, `side_b_in`, `thickness_mm`, `sell_per_kg`, `loss_share`, `density`, rates), `results` JSON; no update API, so effectively immutable |
| `jobs` | **one row = one billed order** | `width_in`, `height_in`, `thickness_mm`, `pieces`, `weight_kg` (the measured finished weight), `price_per_kg`, `density` (snapshot), `sheet_cost_per_kg`, `scrap_per_kg`, calculated snapshots `sheet_weight_kg`, `waste_kg`, `sheet_cost`, `scrap_value`, `profit`; `amount_paise` NOT NULL, multiple of 100; `estimate_id` (no uniqueness); `deleted_at` soft delete. **No status, no confirmation/completion dates, no estimate snapshot.** |
| `payments` | one row per payment | `job_id` NULL = unallocated customer credit; `amount_paise > 0`; `mode_id`; `note`; void fields. **No transaction reference, no advance/final marker, no refund type.** |
| `scrap_sales` | realised scrap revenue | kg, amount, buyer, void fields |
| `audit_log` | change trail | before/after JSON |

There are **no** tables for suppliers, purchases, inventory, stock movements, offcuts, expenses, expense categories, workers, salaries, advances, owner drawings, recurring items, attachments or refunds.

### A.4 Roles and permissions (as implemented)

* Two roles: `owner` and `assistant` (the document calls the assistant "worker"; they are the same role). User creation through the API can only create assistants (`UserIn.role` is `Literal["assistant"]`); owners are created on the command line.
* Owner only: void payment, delete order, customer merge, settings, users, reports, scrap sales, exports, audit, backups, order history, rate prefill.
* Assistant: create/edit orders and estimates (rates and density are filled from the owner's defaults, sending them is a 403), record payments, see dues, customers, orders (no cost/margin/profit/scrap keys: `FORBIDDEN` set in `test_authorization.py`, scanned recursively over every response).
* Enforcement is in the API (`owner_only` dependency, `serializers.py`), not only in the screens.
* The model is **role-only**: a route is either `Me` (any logged-in user) or `Owner`. There is no finer capability, so "may enter expenses but may not open Finance" cannot be expressed today; section C.13 adds it.

### A.5 Current financial logic (D-1, D-2, D-19, D-20)

* **Billed** = live orders' `amount_paise` by `order_date`. **Collected** = non-voided payments by `paid_on`. **Outstanding** = sum over live orders of `max(amount - linked payments, 0)`. **Credit** = non-voided payments with no order; never netted against outstanding.
* A payment aimed at an order is capped at what the order still owes; the excess is stored as a separate credit row. "Apply credit" is an explicit action. Deleting an order detaches its payments into credit (cash never disappears). Voiding is the only way cash leaves the totals.
* **Plate weight** = width x height x pieces x thickness x density (`calc.plate_weight_kg`; the Excel formula; units inches to mm). It is the theoretical weight of the plate *ordered for the job*, **not an inventory sheet**.
* **Margin** = billed - plate weight x typed sheet cost per kg. **Profit** = margin + scrap actually sold (D-1). Estimated scrap (`waste_kg x scrap rate`) is shown as an unrealised estimate and never added to profit.
* **Billing** uses the **measured finished weight** x price per kg, half-up to whole rupees (rounding and "profit from the rounded bill" are still provisional, P-1 / P-2). This already matches the business rule "bill actual finished-piece weight, not material consumed".
* Estimates: loss share (default 30 %) splits the plate weight into usable and lost; the estimate's scrap value is labelled an estimate.

### A.6 Existing reports and exports

`reports.py` (summary, series by day/week/month, daily, weekly, monthly), dashboard (owner: month to date and 8-week series; assistant: counts, billed, collected, dues), Excel exports (orders, dues, payments, report, customer statement), printouts (order slip, quotation, statement). All report figures are derived from `jobs`, `payments`, `scrap_sales` only.

### A.7 Existing tests

538 backend test functions (authorization matrix, API, business rules, calc and golden vectors from the Excel workbook, payments, reports, scrap, backup/restore, schema, security, throttle, idempotency, exports, deleted-orders cash), about 450 frontend unit tests (components, models, a11y with axe, routes) and 8 Playwright spec files against a real backend and temporary database. Not run in this audit.

### A.8 Existing backups and restore

`backup.py`: online backup of the **whole** database file (every future table is included automatically), integrity check, SHA-256 manifest with schema version, retention 30 daily + 12 monthly, optional second copy folder. `restore_backup` is offline only, makes a `pre-restore-*` copy, and **refuses any backup whose schema version differs from the program's** (`backup.py` line ~326). `update.ps1` takes a safety backup before replacing the program and rolls back if the new version does not start.

### A.9 Existing migrations

There is **no migration framework**. `init_db` (`db.py`): on an existing database it accepts version 3, performs one hard-coded additive upgrade for version 2 (create missing tables, bump the number), and raises `SchemaMismatch` for anything else. Consequences that shape the plan:

1. `Base.metadata.create_all` creates **missing tables only**. It never adds a column to an existing table. Every new column on `jobs` or `payments` therefore needs an explicit `ALTER TABLE`.
2. `init_db` runs automatically at application start, without taking a backup first.
3. After any schema bump, **older backups cannot be restored by the new program** (and the new program's backups cannot be restored by an older one). Today this is harmless; after an upgrade it would make every pre-upgrade backup unusable in an emergency.

### A.10 Existing UI structure

Flat sidebar, one page per module, shared components (`Table`, `Tabs`, `Modal`, `Money`, `Badge`, print buttons). Roles are applied with `ownerOnly` flags and again in the API. No inventory, expense, supplier, salary or finance screens exist.

### A.11 Dimension handling (verified in code - high-risk item)

* Estimator labels: **"Side A (in)"** then **"Side B (in)"** (`Estimator.tsx` lines 224, 238); stored as `side_a_in`, `side_b_in`; displayed as "A x B in" (`estimateFormat.ts` line 13).
* Estimate-to-order draft (`services.py` line 389): **`width_in = side_a_in`, `height_in = side_b_in`**.
* Orders: form order is **Width then Height** (`OrderForm.tsx` 397/408); lists and details show **"W x H"** (`OrdersList.tsx` 30, `OrderDetail.tsx` 145); Excel header "Size W x H (in)" (`exports.py` 108/114/125).
* Weight and price are symmetric in the two sides, so a swap changes no total and no existing test would fail; only the produced size would be wrong.
* A relabel alone ("Side A" to "Height") would therefore convert **Height to Width** on every new order. The spec in section C.2 and phase 2 fixes this by a single semantic definition plus pinned exact-number tests.

### A.12 Known limitations and dangerous behaviours (evidence-based)

| # | Finding | Evidence | Risk |
|---|---|---|---|
| L1 | Estimate Side A is converted to order **width**; the requested meaning is A = Height | `services.py:389` | wrong size on production if only labels change |
| L2 | An order cannot exist before it has a **measured weight**, and it is billed at creation. There is no pending/in-progress/cancelled state, no confirmation, no advance-before-bill | `JobIn` requires `weight_kg`; `jobs` has no status | the requested lifecycle cannot be recorded |
| L3 | A payment aimed at an order is capped at what the order owes; before a bill exists the cap is 0, so an advance would be stored as credit, not as an advance on the order | `payments.add_payment` | advance would lose its link to the order |
| L4 | `apply_credit` and `trim_overpaid` **edit existing payment rows in place** (change `job_id`, reduce `amount_paise`) and create split rows. Each change is audited, but the original row is no longer the original | `payments.py` lines ~175-238 | the original amount and order link survive only inside the generic audit log JSON. Fixed without a rebuild by the immutable `payment_adjustments` records and original-value columns of C.4 |
| L5 | A request to a money POST **without** an `Idempotency-Key` is not protected (the web client always sends one) | `api/idempotency.py` line 20-22 | duplicate if another client is added |
| L6 | One global density (`default_density` = first material row); orders and estimates do store the density used (good), but there is no per-material density | `settings_store.py`, `services.default_density` | cannot support MS / SS / aluminium |
| L7 | Schema upgrade has no framework, no automatic backup inside the program, no dry run; restore refuses cross-version backups | A.9 | data safety of the whole upgrade |
| L8 | "Sheet cost" is plate weight x a typed per-kg rate. No purchase cost, no stock, no consumption, no offcut concept | `calc.py` | profit is an estimate of material cost, not actual |
| L9 | Estimated scrap is stored on the order (`waste_kg`, `scrap_value`) and `scrap_on_hand_kg` is derived from it; there is no record of what was really kept as offcut vs thrown away | `reports.summary` | cannot reconcile real leftovers |
| L10 | `thickness_options` can be hard-deleted (reference list only) | `settings_store.delete_thickness` | cosmetic; orders keep their number |
| L11 | Audit log is an ordinary table in the same database (not tamper-proof against someone editing the SQLite file) | `models.AuditLog` | acceptable for a local single-shop system; noted |
| L12 | Backups live on the same disk unless the optional second copy folder is configured | `backup.py`, `OPERATIONS.md` | disk loss loses both |
| L13 | Assistants can read every customer's payments and dues | `api/payments.py` (`Me`) | operational data, not profit; flagged for the owner's awareness |

No behaviour was found that exposes profit, cost or rates to the assistant (A.4).

---------------------------------------------------------------------------------------------------

## B. Requirements traceability matrix

Legend: **I** already implemented, **P** partially implemented, **M** missing, **U** unsafe or incorrect as it stands, **D** requires a business decision (details in section H).

| # | Requirement | Status | Evidence / gap |
|---|---|---|---|
| 3.1 | Estimate and confirmed job are different things | **M** | estimates are separate rows, but "convert" only pre-fills the order form (`order_draft`); `jobs.estimate_id` has no uniqueness |
| 3.2 | Statuses Pending / In Progress / Completed / Cancelled | **M** | no status column (A.3) |
| 3.3 | Payment status separate: Unpaid / Partially / Fully / Overpaid-credit | **P** | `PAID`/`DUE` derived in `job_out`; partial and credit exist as amounts but not as the four named states |
| 3.4 | Order not automatically Completed when created | **U** | creation = billed order (L2) |
| 3.5 | Side A/B to Height/Width, mapping verified | **U** | L1, A.11 |
| 3.6 | Confirmation: snapshot, date, user, no duplicate confirmation, status history | **M** | none exist |
| 4.1 | Bill on actual finished-piece weight | **I** | `calc.order_figures` bills `weight_kg` x price; measured weight is required |
| 4.2 | Distinguish purchased / issued / leftover / scrap / finished / billable weights | **P** | only plate weight, measured weight and derived waste exist (L8, L9) |
| 4.3 | Customer advances, multiple/partial payments, final settlement | **P** | multiple/partial payments exist; advance before a bill does not (L2, L3) |
| 4.4 | Overpayment = credit, explicit apply | **I** | D-3, `apply_credit` (but see L4) |
| 4.5 | Void with reason, history | **I** | D-5, `void_payment`, audit |
| 4.6 | Never overwrite an advance; payment history reconstructable | **P** | a new payment never edits an old one; `apply_credit`/`trim_overpaid`/detach do edit rows (L4). Design: original-value columns + immutable `payment_adjustments` + reconstruction tests (C.4, G); no payment-system rebuild |
| 4.7 | Refunds and cancellations | **M** | no refund concept, no cancel state |
| 4.8 | Cancelled-order advance handling | **M** (rule **confirmed**) | advance becomes customer credit; refund needs a real refund transaction; forfeiture needs an explicit owner decision with a reason; nothing becomes income automatically (D.2) |
| 4.9 | Configurable payment modes (Cash, UPI, Bank transfer, NEFT/IMPS/RTGS, Cheque, Other) | **P** | add/rename/deactivate exist (`/settings/payment-modes`); seeds are Phone Pay, Google Pay, Cash |
| 4.10 | Transaction reference on payments | **M** | no column |
| 5.1 | Inventory by material, thickness, length, width | **M** | none |
| 5.2 | Full sheets and reusable offcuts as separate inventory; scrap not inventory | **M** | none |
| 5.3 | Auditable opening stock, distinguishable from purchases | **M** | none |
| 5.4 | Issue allowed when stock is short; warning, record, flag for owner review | **M** | none |
| 5.5 | Owner adjustments (correct, add, damage, missing, return, reconcile) with reason + audit | **M** | none |
| 5.6 | Per-item low-stock threshold, alerts on dashboard and inventory | **M** | none |
| 6.1 | Purchases per kg and per sheet, all purchase fields | **M** | none |
| 6.2 | Weight = L x W x thickness x density, editable densities, density snapshot, estimated vs measured weight | **P** | formula and density snapshot on orders/estimates exist (`calc`, `jobs.density`); single density only (L6); no purchase weight, no measured-vs-estimated flag |
| 7.1 | Costing method with traceability to the order | **M** | recommendation in D.5 (weighted average) |
| 7.2 | Offcuts returned to stock not charged as consumed; scrap tracked separately; scrap revenue only when sold; no double count | **P** | scrap-revenue-only-when-sold is **I** (D-1); the rest is **M** |
| 8.1 | Job damage vs general damage, no double counting | **M** | none |
| 9.1 | Supplier bills, multiple payments, due dates, overdue alerts, balances, history, references | **M** | none |
| 9.2 | Purchase and payment are separate events | **M** | designed in D.5 |
| 9.3 | Supplier advances / unallocated supplier credit | **M** (design added, not deferred) | `supplier_advances` + `supplier_advance_allocations`, C.6 and D.5 |
| 7.3 | Offcut weight/valuation traceability; irregular shapes; provisional valuation | **M** | `offcut_records`, C.5 and D.4 |
| 5.7 | Shortage reconciliation preserving the original record | **M** | `stock_shortages` + `stock_shortage_resolutions`, C.5 and D.4 |
| 5.8 | Scrap/offcut classification by workers, audited owner correction | **M** | `leftover_classifications`, C.5 and D.4 |
| 10.1 | Worker profiles, salary history with effective dates, monthly snapshots, bonuses, partial payments, advances, recovery, carry-forward | **M** | none |
| 11.1 | Expense ledger with categories (configurable), payments, due dates, recurring, attachments, edit history, no silent delete; **any authorized workshop user may create and edit (confirmed)** | **M** | none; permission separation from Finance in C.13, edit history in `expense_revisions` (C.7) |
| 10.2 | Salary ledger is the only source of salary expense; no duplicate salary/bonus expense entries | **M** | constraints and tests in C.7, C.8, D.6, G |
| 12.1 | Dashboard separates revenue, collections, receivables, material cost, inventory value, supplier/salary liabilities, opex, scrap revenue, drawings, cash flow, profit | **P** | billed, collected, outstanding, credit, margin, scrap sold, profit exist; the rest are **M** |
| 12.2 | Drawings are not expenses; collections are not revenue; purchases not expensed while in stock | **M** | rules defined in section D |
| 12.3 | Provisional vs verified figures labelled | **P** | rounding flagged provisional (P-1/P-2); no "provisional" marker in financial reports |
| 13.1 | Roles owner / worker, restrictions enforced in the API, expense access separate from Finance | **I** (two roles) / **P** (no capability layer; new modules need one) | A.4; capability model C.13 |
| 14.1 | Audit of orders, status changes, bills, payments, voids | **P** | payments, orders, scrap, settings, users audited; no status, supplier, stock, expense or salary entities yet |
| 14.2 | Transactions and idempotency on money POSTs | **I** / **P** | exists (L5); must be applied to every new money route |
| 15.1 | Verified automatic backup before upgrade, dry run, ordered idempotent migrations, rollback, restore compatibility (staged restore: verify, restore to a temporary database, migrate it, validate, then replace), cross-version tests, logging | **M** | A.9: `update.ps1` takes a safety backup and `restore_backup` already stages to a temp file, checks hash/integrity/schema and removes stale WAL files, but refuses any other schema version and has no migrate/reconcile step (F.1a) |
| 15.2 | Legacy orders not blindly marked Completed | **M** (recommended default) | strategy in F.2 |
| 16.1 | Navigation and dashboard for the new modules | **M** | section E |
| 16.2 | Worker dashboard shows no sensitive data | **I** for today's scope; **P** for the new widgets | `api/dashboard.py` |

---------------------------------------------------------------------------------------------------

## C. Proposed database architecture

Conventions (same as today): money = integer paise; per-kg rates and weights = `DecStr` decimals; dates = `Date`; timestamps UTC; every table has `created_at`, `created_by` where a person acts; **financial rows are never deleted** (`voided_at`, `void_reason`, `voided_by`); every write is audited; every money-creating POST accepts `Idempotency-Key` and the server **requires** it for the new routes. Sheet dimensions are stored in **inches** (the unit the application already uses), shown in feet; weights in kg.

### C.1 Migration bookkeeping

| Table | Fields |
|---|---|
| `schema_migrations` | `version` (PK, int), `name`, `applied_at`, `checksum` (SHA-256 of the migration source), `pre_backup` (file name), `rows_before` / `rows_after` (JSON counts), `duration_ms`, `status` |

`meta.schema_version` stays, and moves 3 to 4 (and so on) only after a migration commits.

### C.2 Height / Width semantics (no column rename)

Definition (written into `DECISIONS.md`): `side_a_in` is **Height**, `side_b_in` is **Width**; `jobs.height_in` is Height, `jobs.width_in` is Width. Display everywhere: **"Height x Width"** with letters in print ("H 72 x W 48 in"). Estimate-to-order draft maps `side_a -> height_in`, `side_b -> width_in`. New estimates carry `inputs.dim_v = 2` (JSON, no migration). Existing estimates and orders keep their numbers untouched; estimates without `dim_v` are interpreted by decision UD-2 (H.4). Orders already created from estimates are **not** altered (their `width_in`/`height_in` are the production facts).

### C.3 Order lifecycle (columns added to `jobs`; `ALTER TABLE ... ADD COLUMN`, all nullable or defaulted)

| Column | Purpose |
|---|---|
| `status` TEXT CHECK in (`legacy`,`pending`,`in_progress`,`completed`,`cancelled`) DEFAULT `legacy` | `legacy` = "recorded as a billed order before lifecycle tracking; true production status unknown". **No existing order is changed to `completed`.** |
| `confirmed_at`, `confirmed_by`, `started_at`, `completed_at`, `completed_by`, `cancelled_at`, `cancelled_by`, `cancel_reason` | lifecycle facts, null for legacy |
| `estimate_snapshot` JSON | immutable copy of the estimate's inputs and results at confirmation (written once, never updated) |
| `est_amount_paise` | estimated bill at confirmation (kept forever) |
| `final_weight_kg`, `final_price_per_kg`, `bill_adjustment_paise`, `bill_note`, `bill_finalized_at` | the final bill facts; `weight_kg` / `price_per_kg` stay as the working values already used by `calc` |
| `amount_paise` | **keeps its meaning: the amount currently billed to the customer. It is 0 until the bill is finalized** (the existing CHECK allows 0). Every current query therefore treats a pending or in-progress order as "billed 0, owes 0" without code changes; only the "PAID" test and the order *count* need a lifecycle filter (listed in phase 3) |
| `dim_v` smallint DEFAULT 1 | 1 = legacy meaning, 2 = Height/Width semantics (informational) |

New table `job_events` (append-only): `id`, `job_id`, `at`, `user_id`, `kind` (`confirmed`, `status`, `bill_changed`, `spec_change`, `note`, `cancelled`), `from_status`, `to_status`, `details` JSON. `estimates` gets a **unique partial index** so one estimate can have at most one live confirmed job: `CREATE UNIQUE INDEX uq_job_estimate_live ON jobs(estimate_id) WHERE estimate_id IS NOT NULL AND deleted_at IS NULL AND status != 'cancelled'` (existing data: verified by the dry run before creation; see the dry-run check in F.1).

Payment status (derived, never stored): `unpaid` (paid = 0), `partial` (0 < paid < bill), `paid` (paid = bill), `credit` (paid > bill; only transient, resolved by detaching the excess into customer credit as today). For pending/in-progress orders it is reported against the **estimate** as "advance held".

### C.4 Payments (columns added to `payments`) and refunds

| Change | Purpose |
|---|---|
| `payments.reference` TEXT null (max 80) | UPI/UTR/cheque/transaction reference |
| `payments.purpose` TEXT CHECK (`advance`,`part`,`final`,`credit`) DEFAULT `part` | informational label fixed at insert (advance = recorded while the order was pending/in progress) |
| new table `customer_refunds` | `id`, `customer_id`, `origin_job_id` null (the cancelled order the credit came from), `refunded_on`, `amount_paise` > 0, `mode_id`, `reference`, `reason` (required), `created_by/at`, void fields. **A real refund transaction: money actually leaves.** It consumes customer credit (it cannot exceed the credit available); it reduces cash, never revenue |
| new table `credit_forfeitures` | `id`, `customer_id`, `origin_job_id` null, `amount_paise` > 0, `reason` (required), `decided_by` (**owner only**), `decided_on`, void fields. **The only way customer money becomes income**; it consumes credit and is reported as "other income - forfeited advances" (D.7) |
| `payment_modes` seed additions | UPI, Bank transfer, NEFT/IMPS/RTGS, Cheque, Other added **only if absent**; existing three untouched; owner can rename/deactivate as today |

**Customer credit** (revised definition, affects `payments.customer_balance`, `dues`, `reports.summary`, the dashboard and exports): `credit = sum(live payments with job_id NULL) - sum(live customer_refunds) - sum(live credit_forfeitures)`. Cash collected stays gross (sum of live payments); refunds are shown as cash out.

Existing rows: `purpose` defaults to `part`; `reference` null.

**Payment history integrity (no rebuild of the payment system).** The existing model (one row per payment, in-place link/amount changes by `apply_credit`, `trim_overpaid`, order delete/cancel detach) is kept. What is added is enough immutable information to reconstruct every change without relying on the generic audit log:

| Addition | Detail |
|---|---|
| `payments.orig_amount_paise`, `orig_job_id`, `orig_source` | written once at insert (`orig_source = 'insert'`), never updated (trigger `BEFORE UPDATE OF orig_amount_paise, orig_job_id` aborts). Legacy rows are back-filled in the migration from the first `payment`/`create` snapshot in `audit_log` (`orig_source = 'audit_backfill'`); a row with no such audit entry takes its current values and is marked `'migration_current'` |
| `payment_adjustments` (append-only) | `id`, `payment_id`, `seq` (1, 2, 3 ... per payment), `kind` (`apply_credit`, `detach_order_deleted`, `detach_order_cancelled`, `trim_overpaid`, `split_reduce`, `legacy_from_audit`), `before_amount_paise`, `before_job_id`, `after_amount_paise`, `after_job_id`, `counterpart_payment_id` null (the new row created by a split), `reason` (required, e.g. "applied to order #12", "order #7 cancelled"), `at`, `user_id`, `audit_id`. `UPDATE` and `DELETE` are refused by triggers |
| Guard trigger | `BEFORE UPDATE OF amount_paise, job_id ON payments` aborts unless an adjustment row describing exactly that change (payment, before values, after values, next `seq`) was inserted earlier in the same transaction. A code path that edits a payment without recording why therefore fails loudly instead of silently |
| Legacy changes | for pre-upgrade payments whose audit rows show an `update` or `detach`, the migration inserts `legacy_from_audit` adjustments so the chain is complete; where the audit log cannot establish the history the row stays `migration_current` and is listed in the migration report |

**Reconstruction rule (tested):** for every payment, folding its adjustments in `seq` order from (`orig_amount_paise`, `orig_job_id`) gives exactly (`amount_paise`, `job_id`); each adjustment's *before* equals the previous *after*; for a split the reduction on the source row equals the amount of the counterpart row; and no adjustment changes a customer's total collected. An optional later "immutable receipt + allocation" rebuild is **deferred** (H.3): the architecture can support every requirement with the records above.

**Cancelled orders and advances (confirmed rule).** Cancelling an order with payments detaches them to customer credit in the same way as the existing order-delete rule (D-4): audited, one `payment_adjustments` row per payment (`detach_order_cancelled`), reason "order cancelled". Nothing becomes income and nothing is refunded automatically. The owner may later record a refund (`customer_refunds`), apply the credit to another order (existing "Apply credit"), or - owner only, with a reason - a forfeiture (`credit_forfeitures`).

### C.5 Materials, inventory items and stock ledger

| Table | Key fields and rules |
|---|---|
| `materials` (existing) | add `kind` ('sheet metal'), `active`; seed keeps "Steel" (id 1, 8.2). Owner adds Mild Steel, Stainless Steel, Aluminium with their own density. `default_density` keeps returning material 1 for the existing screens |
| `material_density_history` | `material_id`, `density`, `effective_from`, `changed_by` - a trail only; **every calculation stores its own density copy** (purchase line, opening line, offcut, order) so a later edit never changes an old figure |
| `inventory_items` | `id`, `material_id`, `thickness_mm`, `length_in`, `width_in`, `kind` (`sheet`,`offcut`), `label` (generated, e.g. "Mild Steel 2 mm 96 x 36 in"), `min_stock_qty` null (per-item low-stock threshold), `irregular` bool DEFAULT 0, `active`. **Unique (material_id, thickness_mm, length_in, width_in, kind) for regular items (partial unique index `WHERE irregular = 0`)** - so MS 2 mm and MS 3 mm of the same size are different rows, and an offcut of the same size is a different row from a full sheet. Identical regular offcuts share one item (weighted average applies); **every irregular offcut is its own item with quantity 1**, so unrelated shapes are never averaged together. For an offcut the `length_in`/`width_in` are the **usable dimensions as recorded** (a label and a fit-check for future jobs); they are **never** used as the offcut's area or weight unless the offcut is a regular rectangle (see `offcut_records`) |
| `stock_movements` (append-only ledger) | `id`, `item_id`, `moved_on`, `type` (`opening`, `purchase`, `issue`, `offcut_in`, `adjust_plus`, `adjust_minus`, `damage_job`, `damage_general`, `count_correction`, `return_unused`, `reclass_out`, `reclass_in`), `qty` integer (signed: + in, - out), `unit_cost_paise` null, `total_cost_paise` null, `cost_status` (`priced`, `unpriced`), `ref_purchase_line_id`, `ref_job_id`, `ref_session_id`, `ref_shortage_id` null, `unit_cost_basis` (`average`, `owner_valuation`), `reason` (required for adjust/damage/count/reclass types), `created_by/at`, void fields. **Stock on hand = sum of non-voided `qty`; it is never stored** |
| `opening_stock_sessions` | `id`, `count_date`, `status` (`draft`,`finalized`), `counted_by`, `finalized_by`, `finalized_at`, `note`; lines in `opening_stock_lines` (`session_id`, `item_id`, `qty`, `unit_cost_paise` null, `weight_kg` null, `note`). **Finalizing creates the `opening` movements once; a finalized session is read-only** and later corrections are adjustments |
| `stock_counts` + `stock_count_lines` | physical reconciliation: expected qty (computed at count time, stored), counted qty, variance, reason; confirming creates `count_correction` movements |
| `job_material_closeouts` | one per job (unique `job_id`): `issued_weight_kg`, `finished_weight_kg`, `offcut_weight_kg`, `scrap_weight_kg`, `unaccounted_kg` (kerf/loss, stays in the job's cost), `material_cost_paise`, `offcut_value_paise`, `status` (`provisional`,`final`), `closed_by/at`. Written when the job is completed |
| `scrap_movements` | `id`, `moved_on`, `kg`, `source` (`job_closeout`, `general`, `reclass`), `job_id` null; **scrap has no book value**; selling it (existing `scrap_sales`) is pure income. `scrap_on_hand` = legacy estimate (as today) + new closeout/general kg - kg sold |

Weight fields on purchases and items: `weight_calc_kg` + `density_used` + `weight_measured_kg` null + `weight_basis` (`calculated` or `measured`). **A measured weight is never replaced by a recalculation**; changing a default density never rewrites either value.

**C.5a Offcut records** (`offcut_records`: one per reusable leftover recorded at job closeout; the row is never edited, later facts arrive as `offcut_valuation_events`)

| Field | Purpose |
|---|---|
| `id`, `item_id` | the offcut's inventory item (material and thickness are those of the item; a trigger refuses a mismatch with the issued material) |
| `offcut_movement_id`, `origin_job_id`, `origin_closeout_id`, `origin_issue_movement_ids` (JSON list) | where it came from: the ledger row that put it in stock, the job, and the issue rows of the sheets it was cut from |
| `length_in`, `width_in` | usable dimensions as recorded (for matching future jobs) |
| `irregular` | true when the piece is not a rectangle |
| `weight_calc_kg`, `density_used` | calculated weight = length x width x thickness x density; **offered only when `irregular` is false** |
| `weight_measured_kg`, `weight_basis` (`calculated` or `measured`), `measurement_note` | the actual weighed value and how the weight was established |
| `issued_cost_paise`, `issued_weight_kg`, `cost_per_kg` | **original cost allocation snapshot**: cost and weight of the material issued to the job, and the resulting cost per kg, frozen at closeout |
| `allocation_basis` (`weight_share`), `allocated_cost_paise`, `valuation_status` (`final`, `provisional`), `provisional_reason` | **valuation snapshot**: allocated cost = issued cost x offcut weight / issued weight, half-up to paise, remainder recorded; provisional when the weight is not reliably established |
| `recorded_by/at`, `reviewed_by/at` | who recorded it and who reviewed a provisional value |

Rules:
1. **The bounding rectangle of an irregular piece is never assumed to be its area or weight.** For an irregular offcut `weight_basis` must be `measured`. If a worker saves it without a measured weight the record is accepted (the operation is never blocked), but its `allocated_cost_paise` is **0, `valuation_status = provisional`, reason "weight not established"**; the job is then charged the full issued cost (conservative) and the job's closeout stays provisional.
2. A regular rectangle may use `weight_basis = calculated`; its valuation is `final` and shown as "calculated weight". A measured weight, when entered, is used instead and the calculated one is kept for comparison.
3. Review: the owner enters the measured weight (or confirms the calculated one) on a provisional offcut. That writes an append-only `offcut_valuation_events` row (old weight/value, new weight/value, reason, user, time), updates the offcut's current value through the event (the original `offcut_records` snapshot stays), and the job's closeout turns `final` when no other provisional reason remains. Until then every figure that depends on it is labelled provisional; provisional figures may change on review, **final figures never change**.
4. Plausibility check (warning, never a block): offcut + scrap + finished weight greater than the issued weight by more than 2 % is flagged `needs_review`.
5. Stock value of an item = sum of its movement totals + sum of its valuation-event deltas.

**C.5b Stock shortages** (workers may issue more than the recorded stock; the operation is never blocked)

| Table | Fields and rules |
|---|---|
| `stock_shortages` (immutable once written) | `id`, `item_id`, `job_id`, `issued_at`, `attempted_qty`, `covered_qty` (taken from recorded stock; links to the priced `issue` movement through `covered_movement_id`), `shortage_qty` = attempted - covered (CHECK > 0), `recorded_by/at`, `note`. **The shortage never changes the stock ledger and has no cost**: recorded stock cannot go negative and no cost is invented |
| `stock_shortage_resolutions` (append-only) | `id`, `shortage_id`, `action` (`stock_found`, `owner_valuation`, `no_cost_material`, `entry_error`, `reversal`), `qty` (<= open quantity), `unit_cost_paise` null, `valuation_basis` (text, required for `owner_valuation`), `reason` (required), `resulting_movement_ids` (JSON), `reverses_resolution_id` null, `resolved_by` (**owner only**), `resolved_at` |

Open shortage = `shortage_qty` - sum of non-reversed resolution quantities. **A resolution never edits the shortage row**; correcting a resolution is a new `reversal` row followed by a new resolution. Each resolution is also audited. The effect of each action is in D.4 rule 4.

**C.5c Leftover classification** (usable leftover returns to stock, small unusable pieces become scrap)

`leftover_classifications` (append-only): `id`, `closeout_id`, `job_id`, `offcut_record_id` null, `scrap_movement_id` null, `kind_before` (null for the first classification), `kind_after` (`offcut`, `scrap`), `weight_kg`, `initial` bool, `reason`, `user_id`, `role_at_time`, `at`. A **worker** records the initial classification while closing out the job. After the job is completed only the **owner** can reclassify, with a reason; each reclassification is a new row plus compensating ledger movements (`reclass_out` / `reclass_in` and a `scrap_movements` row with `source = 'reclass'`). Rows are never updated, so material can never move silently between reusable inventory and scrap. Scrap that has already been sold, and offcuts that have already been issued to a job, cannot be reclassified (refused with the reason).

### C.6 Suppliers and purchases

| Table | Key fields |
|---|---|
| `suppliers` | `id`, `name` (unique, case-insensitive), `phone`, `place`, `notes`, `active` |
| `purchases` (bill header) | `id`, `supplier_id`, `invoice_no`, `purchase_date`, `received_on`, `due_date` null, `additional_charges_paise` (freight, loading), `charges_note`, `bill_total_paise` (as invoiced), `notes`, `created_by/at`, void fields. **Unique (supplier_id, invoice_no)** to catch a duplicate entry |
| `purchase_lines` | `purchase_id`, `item_id`, `billing_unit` (`kg` or `sheet`) - **the supplier's own method stays visible**, `billed_qty` (kg or sheets), `unit_price` Decimal (per kg or per sheet), `line_amount_paise` (as billed), `received_sheets` (actual), `weight_calc_kg`, `density_used`, `weight_measured_kg` null, `landed_cost_paise` (line + allocated charges), `cost_per_sheet_paise` (landed / received) |
| `supplier_payments` | `id`, `purchase_id` (required: a payment made against a bill), `paid_on`, `amount_paise` > 0, `mode_id`, `reference`, `note`, `created_by/at`, void fields |
| `supplier_advances` | `id`, `supplier_id`, `paid_on`, `amount_paise` > 0, `mode_id`, `reference`, `note`, `created_by/at`, void fields. Money paid to a supplier **before or without a bill**. It is recorded separately from every purchase |
| `supplier_advance_allocations` | `id`, `advance_id`, `purchase_id`, `amount_paise` > 0, `allocated_on`, `allocated_by`, `note`, void fields. **No cash moves** when an allocation is made. Constraints: the supplier of the advance equals the supplier of the bill; live allocations of an advance never exceed the advance; live allocations plus live payments to a bill never exceed the bill total (otherwise the excess stays as unallocated advance) |

Derived balances (never stored): bill outstanding = bill total - live payments - live allocations; supplier outstanding = sum of bill outstanding; supplier advance remaining = sum of advances - sum of allocations; the supplier screen shows both and the net (a supplier can be owed money by the shop and owe the shop an advance at the same time). A supplier advance **does not increase inventory, is never an expense**, appears as an asset ("supplier advances") and as cash out on its payment date; allocating it to a bill reduces the payable without any new cash. Voiding an advance is refused while it has live allocations (void those first); every create/allocate/void is audited with the reason. A refund of an advance by the supplier is **deferred** (H.3): until then an unusable advance stays on the supplier's account and is visible.

Bill status is derived: unpaid / partly paid / paid / overdue (due date passed and balance > 0). A purchase **creates stock**; a supplier payment or allocation **never** creates an expense (they are different accounting events).

### C.7 Expenses

| Table | Key fields |
|---|---|
| `expense_categories` | `id`, `name` unique, `kind` (`ordinary`, `payroll`), `active`, `sort`, `is_system` - seeded with the 19 listed categories. **17 are `ordinary`** (Electricity, Water, Machine maintenance, Machine repairs, Rent, Transport, Delivery, Fuel, Nozzles, Oils, Lubricants, Consumables, Tea and food, Small workshop purchases, Internet, Phone bills, Miscellaneous). **2 are `payroll` and reserved** (Salaries, Bonuses): they exist only as report headings fed by the salary ledger (C.8) and **cannot be chosen for an ordinary expense entry**. The owner adds/renames/deactivates ordinary categories; system rows cannot be deleted or changed to another kind |
| `expenses` | `id`, `expense_date`, `category_id`, `description`, `amount_paise`, `vendor` (free text) and `supplier_id` null, `due_date` null, `job_id` null (marks a **direct job cost**), `recurring_id` null, `version` int (incremented on edit), `created_by/at`, `updated_by/at`, void fields. **No `worker_id` column and no payroll category**: `category_id` must reference a category of kind `ordinary` (service check plus insert/update trigger, because a SQLite CHECK cannot look at another table) |
| `expense_revisions` (append-only) | `id`, `expense_id`, `revision_no`, `before` JSON (complete previous values), `after` JSON, `edited_by`, `edited_at`, `reason` null. Written in the same transaction as every edit (revision 0 is the original entry). `UPDATE` and `DELETE` are refused by triggers. This is the owner-visible "history" tab of an expense and is independent of the generic audit log |
| `expense_payments` | like `supplier_payments`: `expense_id`, `paid_on`, `amount_paise`, `mode_id`, `reference`; "paid at entry" creates one payment row automatically |
| `recurring_expenses` | `category_id`, `description`, `amount_paise`, `day_of_month`, `active`, `next_due`; **entries are generated by an explicit button ("Create this month's recurring entries")**, not by a hidden background job; generation is idempotent per (template, month) |
| `attachments` | `entity` (`expense`/`purchase`), `entity_id`, `filename`, `mime`, `sha256`, `size_bytes` (cap 3 MB; pdf/jpg/png), `data` BLOB. Stored **inside the database** so the existing backup covers them with no second mechanism |

**Edit rules (confirmed: any authorized workshop user may create and edit).** Creating and editing need the `expenses.write` capability (C.13). Every edit stores before/after values, the editor and the time in `expense_revisions` (and the audit log) and bumps `version`; the row shows "edited by X on date" to the owner. A voided expense can no longer be edited. There is **no delete route**; a wrong expense is **voided by the owner** with a reason (a worker corrects an entry by editing it). Edits of payments, due dates and the amount follow the same rule. Ordinary entries may not duplicate payroll: see the constraints in C.8.

### C.8 Workers, salaries, advances

| Table | Key fields |
|---|---|
| `workers` | `id`, `name`, `phone`, `joined_on`, `left_on` null, `active`, `user_id` null (a login is optional and separate) |
| `salary_history` | `worker_id`, `effective_from`, `monthly_paise`, `set_by/at` - append-only; **a change adds a row, old rows are never edited** |
| `salary_periods` | `worker_id`, `period` ('YYYY-MM'), **`base_paise` (snapshot of the effective salary when generated)**, `status` (`open`,`closed`); **unique (worker_id, period)** |
| `salary_adjustments` | `period_id`, `kind` (`bonus`,`incentive`,`deduction`), `amount_paise`, `reason`, void fields |
| `worker_advances` | `worker_id`, `given_on`, `amount_paise`, `mode_id`, `reference`, `note`, void fields |
| `advance_recoveries` | `worker_id`, `period_id`, `amount_paise`, `note`, void fields - recovery rows are worker-level, so a partially recovered advance **carries forward automatically** (outstanding advance = advances - recoveries) |
| `salary_payments` | `period_id`, `paid_on`, `amount_paise`, `mode_id`, `reference`, void fields |

**The salary ledger is the only source of salary expense.** Period figures (derived, never stored twice):

| Figure | Formula | Accounting meaning |
|---|---|---|
| Salary cost (expense) | `base_paise + bonuses/incentives - deductions` of the period | **the only salary and bonus expense**, recognised by the accrual of the period; reported as "Salaries" (base less deductions) and "Bonuses" (bonus + incentive adjustments) |
| Payable | salary cost - advance recoveries | the amount still to be settled with the worker (a liability) |
| Outstanding | payable - salary payments | liability remaining after payments |
| Outstanding advance | sum of advances - sum of recoveries (worker level, carries forward) | an **asset (receivable from the worker)**, not an expense |

Behaviour: bonuses and incentives are **`salary_adjustments`** of the period (never ordinary expenses). A **salary payment** reduces the liability and is cash out; it creates **no** expense. A **worker advance** is cash out and a receivable; an **advance recovery** reduces the outstanding advance and reduces the salary settlement (payable); it **never** changes the salary expense. "Generate this month" is an explicit owner action, idempotent per worker and month (recommended default for a mid-month raise: H.2).

**Anti-double-counting constraints (each one has an automated test, section G):**

| # | Constraint | Enforcement |
|---|---|---|
| S1 | An ordinary expense cannot use a `payroll` category | service validation + insert/update trigger on `expenses` |
| S2 | `expenses` and `expense_payments` have no worker reference; salary payments, advances and recoveries have no link to expenses | schema (no column, no foreign key either way) |
| S3 | The finance engine reads salary cost only from `salary_periods` + `salary_adjustments`; it never reads payroll categories from `expenses`, so even a row smuggled into the wrong place cannot count twice | engine code + test that inserts a rogue row and proves the totals do not move |
| S4 | One period per worker and month; a closed period accepts no change; a later correction is an adjustment in the current open period with a reason | unique index + status check |
| S5 | A recovery cannot exceed the outstanding advance or the period's payable; a salary payment cannot exceed the outstanding amount (an overpayment must be entered as an advance, explicitly) | service validation + tests |
| S6 | Advances never reach the operating-profit statement; salary payments and advances are cash-flow items only | engine code + tests |
| S7 | Warning (not a block) when an ordinary expense description contains salary, wage, bonus, incentive or advance; owner report "possible duplicate payroll entries" lists such rows | service + report |
| S8 | Voiding a payment, recovery or adjustment is soft, owner-only, reason required, audited; derived figures recompute | existing void pattern |

### C.9 Owner drawings

`owner_drawings`: `id`, `drawn_on`, `amount_paise` > 0, `mode_id`, `note`, `created_by/at`, void fields. Never joined to `expenses`.

### C.10 Indexes and constraints (summary)

Foreign keys everywhere (already ON). Indexes: `stock_movements(item_id, moved_on)`, `(ref_job_id)`, `(review_status)`; `purchases(supplier_id, due_date)`; `expenses(expense_date, category_id)`, `(job_id)`; `expense_payments(expense_id)`; `supplier_payments(purchase_id)`; `salary_periods(worker_id, period)` unique; `payments(job_id)` and `(customer_id)` (add if absent); `job_events(job_id, at)`; CHECKs: positive amounts, whole-rupee rules where the business bills in rupees, `qty <> 0`, `shortage_qty >= 0`, status lists.

### C.11 Historical snapshot strategy

| Fact that must never move | Where it is frozen |
|---|---|
| Estimate values | `estimates.inputs/results` (existing) + `jobs.estimate_snapshot` at confirmation |
| Order bill | `jobs.amount_paise`, plus `est_amount_paise` and `final_*`; every change is an audit row and a `job_events` row |
| Density used | on estimates, orders, purchase lines, opening lines, offcuts |
| Cost of stock leaving | `stock_movements.unit_cost_paise/total_cost_paise` at the moment of the movement |
| Job material cost | `job_material_closeouts.material_cost_paise` |
| Monthly salary | `salary_periods.base_paise` |
| Supplier price | `purchase_lines.unit_price` and `billing_unit` |

### C.12 Migration implications

All of C.3 to C.9 is **additive** (new tables, nullable or defaulted columns). `schema_version` 3 -> 4 through the new runner (section F, phase 1). The only structural risk is the partial unique index on `jobs.estimate_id`, which is created only if the dry run proves no live duplicates exist; otherwise duplicates are listed for the owner first. The append-only tables (`job_events`, `stock_movements`, `payment_adjustments`, `expense_revisions`, `salary_history`, `stock_shortages`, `stock_shortage_resolutions`, `leftover_classifications`, `offcut_valuation_events`) get `BEFORE UPDATE` and `BEFORE DELETE` triggers that abort, so history cannot be rewritten or silently deleted even by a code mistake (voiding is a separate flag column on the tables that have one, not an update of the facts).

### C.13 Permission model (capabilities)

Today a route is either "any logged-in user" or "owner only" (A.4). That cannot express "may enter expenses but may not open Finance", so a small capability layer is added **in the backend** (`permissions.py`: one table role -> capabilities, one dependency `Needs("<capability>")`; the owner role holds every capability; `Owner` stays for routes that are owner-only by nature). The roles stay `owner` and `assistant` ("worker" on screen). The payroll table `workers` describes employees and is unrelated to the login role.

| Capability | Owner | Worker (assistant) | What it guards |
|---|---|---|---|
| `orders.*`, `estimates.*`, `customers.*` (existing) | yes | yes (existing limits stay) | |
| `payments.record` | yes | yes | advances and payments |
| `payments.void`, refunds, forfeitures | yes | no | |
| `inventory.view_qty` | yes | yes | stock quantities, low-stock alerts, order progress |
| `inventory.issue`, `inventory.closeout` (initial leftover classification) | yes | yes | material issue (shortage allowed), job closeout |
| `inventory.view_cost` | yes | no | unit cost, value, purchase rates, supplier names on stock |
| `inventory.adjust`, `inventory.reclassify`, `shortage.resolve`, opening-stock finalize | yes | no | |
| `purchases.*`, `suppliers.*`, supplier payments and advances | yes | no | |
| **`expenses.write`** | yes | **yes (confirmed)** | create and edit ordinary expense entries, add a payment to an expense |
| `expenses.void`, `expenses.manage_categories`, `expenses.history` (revision details), `expenses.totals` | yes | no | |
| `workers.*`, `salary.*`, advances to workers | yes | no | |
| `drawings.*` | yes | no | |
| **`finance.view`** (operating profit statement, cash flow, balances, inventory valuation, supplier and salary liabilities, financial exports) | yes | **no** | the whole Finance module and every report |
| settings, users, backups, audit, restore | yes | no | |

**Separation of expense entry from Finance.** Expense entry/edit lives under its own routes (`/api/expenses`, capability `expenses.write`); every aggregate, report and statement lives under `/api/finance/*` and `/api/reports/*` (capability `finance.view`, owner only). A worker's expense responses contain entry fields only (date, category, description, amount, vendor, paid state, creator, last editor and time): **no totals, no category or period sums, no salary or payroll data, no supplier purchase information, no profit**. Worker dashboards never show expense, salary, supplier, valuation or profit figures. Revoking access to expense entry is done by deactivating the user (existing mechanism); per-user capability overrides are **deferred** (H.3).

Backend guarantees: every route declares a capability; the route-completeness test fails for an undeclared route; the recursive leak scan used for assistants (A.4) is extended with the new sensitive keys (`operating_profit`, `unit_cost`, `landed_cost`, `valuation`, `inventory_value`, `salary`, `base_paise`, `worker_advance`, `supplier_advance`, `drawing`, `supplier`, `bill_total`, `purchase_rate`, `material_cost_paise`, `cash_flow`) and is run on every worker-reachable response including errors and exports.

---------------------------------------------------------------------------------------------------

## D. Financial accounting model

### D.1 Principles

1. **Accrual profit, cash shown separately.** Profit says what the business earned; cash flow says what moved through the till and the bank. The dashboard shows both and a reconciliation between them.
2. **Revenue = final bill of completed orders**, recognised at completion. Legacy orders keep their present recognition (billed on `order_date`) so no historical report changes.
3. **Collections are never revenue.** Advances are a customer liability until the order is completed.
4. **Inventory is an asset.** A purchase raises stock value; material cost is recognised only when material is consumed by a completed job (or written off).
5. **Scrap has no inventory value.** Scrap revenue is recognised only when scrap is sold (D-1, unchanged). Estimated scrap is never profit.
6. **Owner drawings are equity movements**, shown below operating profit, never in expenses.
7. Provisional vs final: any figure that rests on an open stock shortage, a provisional offcut valuation, an order not yet finalized, an unconfirmed rounding rule (P-1/P-2) or an unreviewed stock discrepancy is labelled **provisional** on screen and in exports. Provisional figures may change when the review is done; **final figures are never restated** (later corrections are dated events in the period in which they are made).
8. **Terminology.** The headline figure is **operating profit** (management figure), never "net profit" or "audited profit". The statement is named "Operating profit statement". The screens avoid the bare word "profit" except in "operating profit" and "gross profit".
9. **Scope limit.** This is not statutory accounting: no GST/tax accounting, depreciation, provisions, or double-entry ledger (see the scope limit at the top). Where a figure is a management estimate (for example calculated weights, weight-share offcut values) it says so.
10. **One home per rupee.** Each amount is counted in exactly one place: customer money, supplier money, salary money, ordinary expense, stock value or job cost. The reconciliation identities in D.9 exist to prove it.

### D.2 Customer money

| Event | Effect |
|---|---|
| Order confirmed (pending) | no revenue, no receivable; estimate shown as "expected" |
| Advance received | cash in; **customer advance (liability)**; linked to the order, stays linked after the final bill |
| Order completed, final bill set | **revenue = final bill**; receivable = bill - payments; advances are released against it |
| Further / partial payment | cash in; receivable down |
| Payment above the bill | excess becomes customer credit (existing rule); never revenue |
| Void | removes the cash from totals, row kept, reason and audit |
| Cancel with advance | **confirmed rule:** the advance becomes **customer credit** (detached from the cancelled order, audited, history kept). A refund is only a real refund transaction; forfeiture is an explicit owner decision with a reason; nothing becomes income automatically. Effects in the table below |

**Financial effect of each cancelled-order outcome** (example: advance 1,500 received, order cancelled; material already issued is closed out separately, D.4 rule 9)

| Outcome | Cash | Customer credit (liability) | Revenue | Other income | Operating profit | Cash flow statement |
|---|---|---|---|---|---|---|
| Advance received (before cancellation) | +1,500 | +1,500 held on the order as an advance | 0 | 0 | 0 | collection +1,500 |
| **Cancelled: default** - becomes credit | 0 | stays 1,500 (now unlinked credit) | 0 | 0 | **0** | no new movement |
| Credit applied to another order (existing "Apply credit") | 0 | -1,500 | counted when that order is completed | 0 | via that order | none (cash was collected earlier) |
| **Refund** transaction of 1,500 (owner records an actual payout) | -1,500 | -1,500 | 0 | 0 | **0** | refund out 1,500 |
| **Forfeiture** 1,500 (owner decision, reason required) | 0 | -1,500 | 0 | **+1,500** | **+1,500**, in the period of the decision | none |
| Partial refund 500 then forfeiture 1,000 | -500 | -1,500 | 0 | +1,000 | +1,000 | refund out 500 |

### D.3 Material and weights - the six different quantities

| Quantity | Meaning | Where recorded | Used for |
|---|---|---|---|
| Purchased sheet weight | weight of sheets bought (measured or calculated) | `purchase_lines` | supplier billing by kg, stock cost per kg |
| Material issued to a job | whole sheets / offcuts taken from stock for the job | `stock_movements` type `issue`, `job_material_closeouts.issued_weight_kg` | material cost |
| Reusable leftover | offcuts put back as inventory | `stock_movements` type `offcut_in`, `offcut_weight_kg` | reduces the job's cost, becomes stock |
| Scrap | unusable pieces | `scrap_movements`, `scrap_weight_kg` | zero value until sold |
| Actual finished-piece weight | weight of the delivered pieces | `jobs.final_weight_kg` | **customer billing only** |
| Final customer billable weight | finished weight (any agreed adjustment is a separate rupee adjustment, `bill_adjustment_paise`, with a note) | `jobs.final_weight_kg`, `final_price_per_kg` | revenue |

`issued = finished + offcut + scrap + unaccounted` (kerf and measurement loss). `unaccounted` is displayed and stays in the job's cost.

### D.4 Inventory costing: recommended method = **moving weighted average cost per inventory item**

Why (against FIFO):

* The architecture is a single SQLite file with Decimal-as-text and an append-only ledger idea already used for payments; a running average is one number per item and is recomputed from the ledger, so it is easy to audit and to test.
* Offcuts are created from mixed lots. FIFO would need cost layers that split when a sheet is cut and re-merge when an offcut is returned; that is the most error-prone part of FIFO for a workshop. With a weighted average, an offcut simply enters its own item at the cost per kg of the material that was issued.
* The numbers the owner sees (cost of a sheet) are stable and explainable; the difference to FIFO is small when prices move slowly.

Rules:

1. **Purchase**: landed cost per sheet = (line amount + share of additional charges) / sheets *received*. Charges are shared pro rata to line amounts (recommended default RD-3, H.2). Item average = (old value + new landed cost) / (old qty + received qty), kept in exact Decimal; each movement's total is rounded to paise half-up and the rounding remainder is carried on the movement (no value is lost or invented).
2. **Per-kg supplier billing**: the line amount is the invoice amount for the billed kilograms; cost per sheet = line amount / received sheets (the supplier's weight is the measured weight when one is recorded; otherwise the calculated weight and the line is flagged "estimated weight").
3. **Issue to a job**: cost = qty x current average of the item. The cost is stored on the movement and never recalculated.
4. **Shortage (confirmed rule: workers may issue despite insufficient recorded stock; the operation is never blocked).**
   * The system records three things separately in `stock_shortages` (C.5b): the quantity the worker **attempted** to issue, the quantity **covered by recorded stock** (a normal priced `issue` movement at the item's average cost), and the **unverified shortage** (attempted - covered).
   * **No cost is invented** for the shortage and the ledger is not pushed negative. The job's closeout is `provisional` (reason "open shortage"); the job's material cost excludes the unvalued quantity and a separate "unvalued material issued" line shows it; **the job's cost and profit stay provisional** until every shortage of the job is resolved.
   * The warning, the worker, the date and the item are recorded and the owner sees it under "Needs review".
   * **Owner resolution actions** (each is an append-only `stock_shortage_resolutions` row; the original shortage record is never edited, and a mistaken resolution is reversed by a new reversal row):
     | Action | Meaning | Ledger effect | Job cost effect |
     |---|---|---|---|
     | `stock_found` | the material did exist but was never recorded (late purchase or opening-stock omission) | the owner first records the missing stock through a purchase or `adjust_plus` (own audited event); the resolution then issues the quantity at the item's average | priced at the average |
     | `owner_valuation` | the owner states a cost (supplier quote, last known price, with a written basis) | `adjust_plus` and `issue` of the same quantity at the owner's unit cost (`unit_cost_basis = owner_valuation`); the item's average does not change | priced at the owner's cost; marked "owner valuation" |
     | `no_cost_material` | customer-supplied or already-expensed material | none | zero cost, with the reason shown |
     | `entry_error` | the issue did not really happen | none | quantity removed from the job's issue |
     | `reversal` | undo an earlier resolution | the reverse of its ledger rows | cost returns to provisional |
   * Resolving the last open quantity of a job's shortages turns the closeout `final` when no other provisional reason (for example an offcut valuation) remains. Provisional figures may change then; once final they are never restated.
5. **Offcut return**: **weight-share valuation (recommended default, kept)**: offcut value = issued cost x offcut weight / issued weight (C.5a). The offcut goes into its own item and its record preserves material, thickness, usable dimensions, calculated and measured weights, the weight basis, the irregular flag, the original job and issue movements, and the cost-allocation and valuation snapshot. Example: 1 sheet issued at Rs 3,600, 50 kg; a rectangular offcut **measured at 6 kg** returns at 6 / 50 x 3,600 = Rs 432; the job is charged 3,600 - 432 = Rs 3,168. **If an irregular offcut has no measured weight, its value is 0 and provisional** (the bounding rectangle is never used as its weight), the job keeps the full issued cost and stays provisional until the owner records the weighed value.
6. **Scrap**: transferred at zero value; its cost stays in the job's material cost (that is the cost of cutting). It is not an expense a second time.
7. **Damage**: job damage = a `damage_job` movement charged to that job's direct cost (the item leaves stock at its average); general damage = `damage_general`, an operating write-off. A damaged quantity is one movement, so it can be counted once only.
8. **Adjustments** (plus/minus/count) require a reason; plus adjustments are priced at the item's current average unless the owner enters a cost; they are audited.
9. **Cancelled job after issue**: the material must be closed out (returned, offcut, scrap, or lost); material that is lost is cost of the cancelled job (reported as "loss on cancelled jobs", an operating cost).
10. **Classification and reclassification (confirmed rule).** Usable leftover returns to stock; small unusable pieces become scrap. A worker classifies leftovers while closing out the job; after that only the owner can reclassify, with a reason, and every correction is an audited `leftover_classifications` row (C.5c). Effects, always dated in the period of the correction (a closed job's cost is **not** restated): offcut -> scrap removes the offcut at its recorded value (`reclass_out`), adds the weight to scrap at zero value, and the removed value is charged to the signed operating line "Inventory reclassification"; scrap -> offcut (only while that scrap is unsold) adds an offcut valued by the same weight-share rule from the original closeout (`reclass_in`) and credits the same line. Nothing moves between reusable stock and scrap except through these events.

### D.5 Supplier money

| Event | Cash | Stock | Supplier payable | Supplier advance (asset) | Expense |
|---|---|---|---|---|---|
| Purchase bill recorded (goods received) | 0 | + landed cost | + bill total | 0 | **none** |
| Payment against a bill | - amount | 0 | - amount | 0 | **none** |
| Supplier advance paid (no bill yet) | - amount | **0** | 0 | + amount | **none** |
| Advance allocated to a bill | **0** | 0 | - allocated | - allocated | **none** |
| Void of any of the above (owner, reason) | reversed | reversed | reversed | reversed | none |

Bill outstanding = bill total - live payments - live allocations; supplier outstanding = sum over bills; advance remaining = advances - allocations. Overdue = due date passed and bill outstanding > 0. The supplier advance feature is **designed in** (C.6); the only part deferred is a refund of an advance by the supplier (H.3), so an unusable advance simply stays visible on the supplier's account.

### D.6 Salaries and expenses

* **The salary ledger is the only source of salary and bonus expense** (C.8). Salary cost of a period = `base + bonuses/incentives - deductions`, recognised through the period accrual. Bonuses and incentives live only in `salary_adjustments`.
* **Salary payments** reduce the salary liability and are cash out; they create **no** expense. **Worker advances** are cash out and a receivable (asset). **Advance recovery** reduces the outstanding advance and reduces the salary settlement (payable); it never changes salary expense.
* **Ordinary expenses** (17 ordinary categories) are recognised on their date; paying one later is a cash event only. They cannot use the reserved Salaries/Bonuses categories and carry no worker reference, so a salary or bonus cannot be entered a second time as an expense (constraints S1-S8, C.8).
* A **direct job cost** (expense linked to a job) is part of that job's cost and is never also shown as an operating expense.
* Recurring expenses create ordinary expense rows, only by an explicit action.

### D.7 Operating profit statement (period [start, end))

| Line | Definition |
|---|---|
| 1 Revenue | final bills of orders completed in the period + legacy orders by their order date + extra-cutting income by its date |
| 2 Material cost consumed | issued cost less allocated offcut value, from the closeouts of those orders (unvalued shortage quantity excluded and shown separately); legacy orders: their stored `sheet_cost` as today (flagged "estimated rate-based") |
| 3 Direct job costs | expenses and damage linked to those orders |
| 4 **Gross profit** | 1 - 2 - 3 |
| 5 Scrap sale revenue | non-voided scrap sales in the period |
| 5b Other income - forfeited advances | non-voided `credit_forfeitures` in the period (owner decisions; normally 0) |
| 6 Operating expenses | **Salaries** and **Bonuses** (from the salary ledger only) + ordinary expenses by category (not direct) + general damage write-offs + loss on cancelled jobs + "Inventory reclassification" (signed, D.4 rule 10) |
| 7 **Operating profit** | 4 + 5 + 5b - 6 (management figure, not audited accounts) |
| 8 Owner drawings | shown below, **not** deducted in 7 |
| 9 **Retained amount after drawings** | 7 - 8 |

Every line carries a **provisional** marker when it depends on an open shortage, a provisional offcut valuation, an unfinalized order or an unconfirmed rounding rule. Existing "margin" and "profit" fields stay (documented as gross profit including scrap sold, before operating expenses) so old reports do not move. Scope limits: see the top of this document.

### D.8 Numerical example (one month, all figures in rupees)

Opening position: 2 sheets of "MS 3 mm 96 x 36 in" valued at 3,400 each = 6,800; worker advance receivable 3,000 (given last month); no supplier balances, no customer advances, no salary payable.

1. **Purchase:** 10 sheets at 3,600 = 36,000 + freight 400 = bill 36,400; landed 3,640 per sheet. New average = (6,800 + 36,400) / 12 = **3,600** per sheet.
2. **Supplier payments:** 20,000 and 10,000 = 30,000. Payable 6,400 due 30 Nov. (Purchase and payments are separate events.)
3. **Job J1:** estimate 4,500; **advance 1,500** at confirmation (cash in, customer liability). Issue 1 sheet (cost 3,600; calculated 50 kg). Completed: finished weight 42 kg x Rs 100 = **final bill 4,200**; rectangular offcut **measured 6 kg** returned (value 6/50 x 3,600 = 432); scrap 1.5 kg (value 0); unaccounted 0.5 kg (kerf). **Material cost = 3,600 - 432 = 3,168.** Direct cost (delivery) 150. The customer pays 2,700 more: paid in full (1,500 + 2,700).
4. **Other completed jobs together:** revenue 70,000; 9 sheets issued (32,400); measured offcuts returned valued 2,400, so material cost 30,000; direct costs 1,850; collected 50,000 (20,000 receivable at month end).
5. **Scrap sold:** 20 kg for 600.
6. **Salary ledger (Worker A):** base 15,000 + bonus (an adjustment) 1,000 = **salary cost 16,000**; advance recovery 3,000, so **payable 13,000**; salary payment 13,000 in cash.
7. **Ordinary expenses:** electricity 2,500, rent 8,000, consumables 1,200 (all paid). **Storage damage:** one offcut valued 300 damaged in storage (inventory write-off).
8. **Owner drawings:** 10,000.

**Operating profit statement**

| Line | Calculation | Result |
|---|---|---|
| Revenue | 4,200 + 70,000 | **74,200** |
| Material cost consumed | 3,168 + 30,000 (cross-check: issued 36,000 - offcuts returned 2,832) | **33,168** |
| Direct job costs | 150 + 1,850 | **2,000** |
| Gross profit | 74,200 - 33,168 - 2,000 | **39,032** |
| Scrap sale revenue | | **600** |
| Other income (forfeited advances) | none | 0 |
| Operating expenses | Salaries 15,000 + Bonuses 1,000 (ledger) + electricity 2,500 + rent 8,000 + consumables 1,200 + storage damage 300 | **28,000** |
| **Operating profit** | 39,032 + 600 + 0 - 28,000 | **11,632** |
| Owner drawings (shown separately) | | 10,000 |
| **Retained amount after drawings** | 11,632 - 10,000 | **1,632** |

**Stock reconciliation (holds):** opening 6,800 + purchases 36,400 - issues (10 sheets x 3,600 = 36,000) + offcuts returned 2,832 - storage damage 300 = **9,732** closing = 2 full sheets 7,200 + offcuts (432 + 2,400 - 300 = 2,532). Material consumed 36,000 - 2,832 = 33,168 = statement line. The 300 is only in operating expenses; scrap carries no value; the purchase never touched expenses.

**Cash flow statement**

| In | | Out | |
|---|---|---|---|
| Customer collections (4,200 + 50,000) | 54,200 | Supplier payments | 30,000 |
| Scrap sale | 600 | Direct job costs | 2,000 |
| | | Electricity, rent, consumables | 11,700 |
| | | Salary payment (net of the 3,000 recovery) | 13,000 |
| | | Owner drawings | 10,000 |
| **Total in** | **54,800** | **Total out** | **66,700** |
| **Net cash movement** | | | **-11,900** |

**Bridge from operating profit to cash (general formula; each line is a balance-sheet change):**

| Item | Month value | Effect on cash |
|---|---|---|
| Operating profit | 11,632 | +11,632 |
| Increase in customer receivables (completed, unpaid) | +20,000 | -20,000 |
| Increase in customer advances and credit held | 0 (J1 advance received and used within the month) | 0 |
| Increase in inventory and work in progress | +2,932 (6,800 -> 9,732, includes the 300 write-off) | -2,932 |
| Increase in supplier payable | +6,400 (36,400 - 30,000) | +6,400 |
| Increase in supplier advances (asset) | 0 | 0 |
| Increase in salary payable | 0 (accrued 16,000 - recovered 3,000 - paid 13,000) | 0 |
| Increase in worker advances receivable | -3,000 (3,000 -> 0) | +3,000 |
| Increase in unpaid ordinary expenses | 0 | 0 |
| Owner drawings | 10,000 | -10,000 |
| **Net cash movement** | | **-11,900** |

11,632 - 20,000 - 2,932 + 6,400 + 3,000 - 10,000 = **-11,900**, equal to the cash flow statement. Result of the recheck: **every example above reconciles without adjusting any number.** Points checked specifically: salary expense (16,000) is greater than salary cash (13,000) by exactly the 3,000 advance recovery, which is the fall in the advance receivable and not an expense; the 30,000 supplier payments are neither expense nor stock; the closing stock value already contains the damage, so the damage is not subtracted twice in the bridge; the customer advance of 1,500 is neither revenue nor a receivable after J1 is completed and paid. Assumptions: all jobs were completed by month end (no work in progress), direct costs and ordinary expenses were paid in the month, and the offcut weights are measured.

**Additional worked cases (separate from the monthly totals; each reconciles on its own)**

| Case | Facts | Result |
|---|---|---|
| Salary, partial recovery | advance 3,000, only 1,000 recovered this month; cost 16,000 | payable 15,000; outstanding advance 2,000 carries forward; salary cost still 16,000; a payment of 8,000 leaves 7,000 outstanding |
| Salary change | raise next month | a new `salary_history` row; the generated period's `base_paise` is untouched |
| Supplier balance | invoice 50,000, paid 20,000 then 10,000 | outstanding 20,000, due 30-Nov-2026, overdue from 1-Dec until paid; stock rose by the full invoice, payments created no expense |
| **Supplier advance** | advance 5,000 to supplier S2 on 1 Nov; bill 12,000 on 10 Nov; allocate 5,000; pay 4,000 | after the advance: cash -5,000, asset +5,000, stock 0, expense 0. After the bill: stock +12,000, payable 12,000. After allocation: payable 7,000, advance remaining 0, **no cash**. After the payment: payable 3,000. Check: cash out 5,000 + 4,000 = 9,000 = 12,000 - 3,000 outstanding; expense 0 |
| **Shortage** | job J3 attempted 3 sheets, recorded stock 2 | covered 2 x 3,600 = 7,200 priced; shortage 1 sheet unpriced, ledger unchanged, J3 provisional ("unvalued: 1 sheet"). Owner resolves `owner_valuation` at 3,500 with a written basis: `adjust_plus` 3,500 and `issue` 3,500 (item average and stock value unchanged), J3 material cost 7,200 + 3,500 = 10,700 and final. Discrepancy explained: the 3,500 is a cost in the P&L with no cash or supplier entry in the period, because the sheet was bought before the system recorded stock |
| **Irregular offcut** | J4 issued 1 sheet (3,600, 50 kg); irregular leftover, not weighed | value 0, provisional, J4 cost 3,600 provisional. After weighing 8 kg: value 8/50 x 3,600 = 576, J4 cost 3,024 final, stock +576 |
| **Reclassification** | the 432 offcut of J1 is later judged unusable (owner, reason) | stock -432, scrap +6 kg at zero value, "Inventory reclassification" +432 in the period of the correction; J1 is not restated; a later scrap sale of those kg is income only when sold |
| **Payment adjustment** | payment P 2,000 on order #5; the order is lowered to 1,500 | P reduced to 1,500 (still #5), new credit row P2 500; adjustment row: before (2,000, #5), after (1,500, #5), counterpart P2, reason, user, time. Reconstruction: P original 2,000 -> 1,500 and P2 original 500; customer collected 2,000 before and after |
| **Cancelled order** | see the outcome table in D.2 | default credit: profit 0; refund: cash -1,500, profit 0; forfeiture: other income +1,500 |

### D.9 Reconciliation checks (each becomes an automated test)

1. **Customer cash:** collected = sum of live payments by date; refunds are cash out; customer credit = unlinked live payments - live refunds - live forfeitures and is never negative; no adjustment changes a customer's total collected.
2. **Customer orders:** completed bills - payments linked to them = outstanding; advances held = payments linked to non-final orders; credit is separate and never netted.
3. **Payment history:** for every payment, folding its `payment_adjustments` in order from the original amount and order gives the current amount and order; each step's *before* equals the previous *after*; split reductions equal the new row; legacy rows are either reconstructable or listed as `migration_current`.
4. **Stock:** per item, sum of non-voided movements = on hand; value = movement totals + valuation-event deltas; opening + purchases - issues + offcut returns +/- adjustments = closing, per item and in total; an open shortage never changes on-hand or value.
5. **Shortage:** attempted = covered + shortage; open = shortage - non-reversed resolutions, never negative; an `owner_valuation` or `stock_found` resolution leaves the item's quantity and value unchanged; job cost rises only by the resolved quantity.
6. **Offcuts:** allocated value = issued cost x offcut weight / issued weight (half-up) and the allocations of a closeout never exceed its issued cost; an irregular offcut without a measured weight has value 0 and is provisional; provisional items make their job and the statement provisional.
7. **Material cost:** statement line 2 = sum of closeout costs of completed orders in the period = issues - offcut allocations (excluding unvalued shortage).
8. **Supplier:** bill outstanding = bill total - payments - allocations; advance remaining = advances - allocations and never negative; payments, advances and allocations never appear in expenses or in stock value.
9. **Salary:** salary cost = sum of (base + bonuses/incentives - deductions); payable = cost - recoveries; outstanding = payable - payments; outstanding advance = advances - recoveries; the Salaries and Bonuses lines equal the ledger; the payroll categories hold no ordinary expense rows; salary payments and advances appear only in cash flow.
10. **Statement and cash:** the lines add up to operating profit; operating profit bridged with the balance changes of D.8 equals the cash flow statement; retained amount = operating profit - drawings.
11. **Legacy figures:** on a migrated copy, every existing report number (billed, collected, outstanding, margin, scrap sold, profit) equals the pre-migration value.
12. **No double counting:** a damaged unit appears in exactly one of job cost, operating expenses; a payment appears in exactly one of customer or supplier money; a purchase, supplier payment, supplier advance or salary payment never appears in expenses; a drawing never appears in expenses; scrap appears once (revenue when sold); a reclassified offcut leaves stock once and reaches the statement once.

---------------------------------------------------------------------------------------------------

## E. UI / UX proposal

### E.1 Navigation (owner)

```
Dashboard
Estimates
Orders            tabs: Pending | In progress | Completed | Cancelled | Legacy | All
Customers
Customer Payments (existing "Payments & Dues")
Inventory         Stock | Offcuts | Purchases | Suppliers (bills, payments, advances) | Adjustments & counts | Opening stock | Needs review
Expenses          Ledger | Categories | Recurring        (entry and edit: owner and workers)
Workers           Profiles | Salary periods | Advances    (owner only: the salary ledger)
Supplier Payments (also reachable from a purchase)
Finance           Operating profit | Cash flow | Balances | Owner drawings   (owner only)
Reports  Scrap sales  Settings  Backups  Audit log  Account
```

"Production" is not a separate module: it is the Pending / In progress tabs of Orders plus a status action on each order (avoids a second place to look). Keep the existing pages and routes working; new entries are added to `NAV_ITEMS` with the existing `ownerOnly` flag.

### E.2 Worker (assistant) navigation

Dashboard (operational), Estimates, Orders, Customers, Customer Payments, Inventory (**quantities only**, with the job closeout and shortage-warning screens), **Expenses (create and edit entries, confirmed)**, Account. Nothing from Finance, Workers and salaries, Suppliers, Purchases (rates), Settings, Reports, Backups, Audit. Expense entry is a separate permission from Finance (C.13): the Expenses screen shows entries, never totals or statements.

### E.3 Main screens

| Screen | Contents |
|---|---|
| Order detail | status chip and separate payment chip; timeline from `job_events`; estimated block (read-only after confirmation) beside the final block; payments table (advance / part / final, reference, voided shown struck through); actions by status: Confirm, Record advance, Start, Issue material (shortage warning inline), Add note, Complete and set final bill (finished weight, rate, adjustment + note, offcut and scrap weights), Cancel (choose what to do with advances), Record payment |
| Estimate detail | "Confirm job" dialog (customer shown, specs copied, optional advance with mode and reference); a confirmed estimate shows its order and cannot confirm twice |
| Inventory stock | one row per item (material, thickness, size, kind), on hand, minimum, low-stock badge, last cost (owner only), value (owner only); filters: material, thickness, kind, low only |
| Purchase form | supplier, invoice no, date, due date, lines (item, billing unit kg/sheet, billed qty, price, received sheets, calculated and measured weight, density used), additional charges, total check, payment status |
| Opening stock | draft session, grid of counted items, "Finalize" confirmation that states it cannot be edited afterwards |
| Adjustments | reason-required dialogs: correct quantity, add found stock, damaged (job / general), missing, return leftover, stock count with variance table |
| Needs review (owner) | open stock shortages (job, user, date, attempted / covered / shortage), resolution actions of D.4 rule 4 with a mandatory basis and reason, the history of earlier resolutions and reversals; provisional offcuts awaiting a measured weight; discrepancies flagged by the plausibility check |
| Job closeout (worker and owner) | issued weight and cost, finished weight, leftover pieces classified as reusable offcut (dimensions, irregular flag, calculated/measured weight, note) or scrap; provisional markers; after completion only the owner can reclassify, with a reason |
| Expense ledger | date, category (ordinary categories only), description, vendor, amount, paid status, due, created by / last edited by and when; filters: period, category, unpaid, due soon; attachment icon. Owner additionally: revision history tab (before/after), void, totals. A warning appears if the description looks like salary, wage or bonus ("use Workers > Salary") |
| Workers (owner) | profile, salary history with effective dates, period table (base, bonus, deductions, recoveries, payable, paid, outstanding), advances with outstanding balance; the report "possible duplicate payroll entries" |
| Supplier account (owner) | bills with status and due dates, payments, advances and allocations, outstanding and advance-remaining balances, net position |
| Payment detail | every adjustment of the payment (original amount and order, each change with date, user and reason, resulting amount and order) |
| Finance (owner) | operating profit statement (lines of D.7) with provisional flags, cash flow with the operating-profit-to-cash bridge, balances panel (customer dues, advances held, supplier payable, salary payable, worker advances receivable, inventory value, work in progress) |
| Dashboard (owner) | tiles: pending / in-progress / completed counts, customer outstanding, supplier outstanding and overdue, low-stock alerts, recent expenses, salary liabilities, revenue and operating profit (provisional flag), cash flow, items needing review; existing month series kept |
| Dashboard (worker) | pending and in-progress jobs, today's collections and dues as today, low-stock alerts (item and quantity only) |

### E.4 Indicators and forms

Status chips: Pending (grey), In progress (blue), Completed (green), Cancelled (red outline), Legacy (neutral "recorded before tracking"); payment chips: Unpaid, Partly paid, Paid, Credit. A yellow "Provisional" badge wherever D.1 point 7 applies. All inputs validated on the server; money buttons disable after the first click and send an idempotency key; destructive-looking actions (void, cancel, finalize opening stock) use the existing confirm dialog with a reason field.

---------------------------------------------------------------------------------------------------

## F. Migration and rollout plan

### F.1 Safe migration framework (phase 1, before any schema change)

1. `schema_migrations` table and an ordered list of migration steps in code (`v4`, `v5` ...), each one idempotent (checks before it adds a column or table) and run in **one transaction**.
2. **Automatic verified pre-migration backup**: the program refuses to migrate unless `create_backup` + `verify_backup` succeed first; the backup name is stored in `schema_migrations.pre_backup`. If the backup fails, nothing is changed and startup stops with a clear message.
3. **Dry run**: a CLI command `migrate --dry-run` copies the database to a disposable temp file (verified copy), migrates the copy, prints per-table row counts and the legacy report totals before and after, and deletes the copy. It never opens the live file for writing.
4. **Failure behaviour**: any exception rolls back the transaction, the database is exactly as before, the application does not start, the log contains the step name and error (no secrets or customer data), and the message names the backup to restore.
5. **Rollback**: stop the program, run `restore.ps1` with the pre-migration backup (the old program version still reads it). Data entered after the upgrade is lost on rollback, so the rollout rule is "upgrade when no one is entering data; keep the old program folder (`app.previous`, existing `update.ps1` feature)".
6. **Restore compatibility**: a backup with an **older** schema version is accepted but is **never restored over the live file and migrated afterwards**: it is restored to a temporary database, migrated and validated there, and only then swapped in (F.1a). A **newer** backup than the program is refused. The manifest keeps the schema number and, for backups made by the new program, the table row counts and the legacy report totals. A test lists every table of the live schema and fails if one is not present in a created backup.
7. **Cross-version tests**: frozen v3 database fixtures (empty, small realistic with synthetic data) migrated to v4, v5...; backups taken at each version restored by the latest program.
8. **Data preservation checks**: dry run and tests compare row counts, `sum(amount_paise)`, collected, outstanding, credit, scrap totals and the audit-log count before and after; any difference fails.
9. **Migration logging**: a rotating log line per step (version, start, end, row counts, backup name) plus the `schema_migrations` row.

### F.1a Staged restore and staged upgrade (offline; the application must be stopped)

Principle: **never restore directly over the live database and migrate afterwards.** What exists today (`backup.py`, A.8) is already partly right: it verifies the backup, probes for an exclusive lock, makes a verified `pre-restore` copy with the SQLite backup API, copies to a temporary file beside the database, checks hash and schema, removes stale `-wal`/`-shm` files and renames atomically, then re-checks. It refuses every other schema version and has no migrate or reconcile step. The new procedure below keeps those safeguards and adds the missing ones. The same staging is used by `migrate --apply` for a program upgrade: the live file is never migrated in place.

| # | Step | Check | Failure behaviour |
|---|---|---|---|
| 1 | **Verify the source backup** | manifest present, SHA-256 equals the manifest, `integrity_check` ok, schema version readable and not newer than the program | refuse with the failed check named; nothing is created or changed |
| 2 | **Restore to a temporary database** | copy through the SQLite backup API into a new file in a staging folder on the **same drive** as the live database (so the final rename is atomic), journal mode DELETE (a single self-contained file, no `-wal`) | delete the staging folder; the live database is untouched |
| 3 | **Verify the restored copy** | `integrity_check`, `foreign_key_check`, schema version, expected table list for that version | delete staging; refuse |
| 4 | **Run required migrations on the temporary copy** | the ordered, idempotent migration steps of F.1, each in one transaction; the source backup stays the unchanged pre-migration original | roll back, delete staging, name the failing step; the live database and the source backup are untouched |
| 5 | **Validate counts and reconciliation totals** | per-table row counts equal before and after for every existing table; legacy totals (billed, collected, outstanding, credit, margin, scrap sold, audit-log count) identical; payment reconstruction (C.4) passes; for backups made by the new program the totals stored in the manifest equal the recomputed totals | any difference blocks the swap; staging is deleted (or kept under a clearly named folder with `--keep-staging` for diagnosis) |
| 6 | **Preserve the current live database** | a verified `pre-replacement` backup of the live database (backup API, WAL-safe, manifest, hash verified); then `PRAGMA wal_checkpoint(TRUNCATE)` and confirmation that the live `-wal` is empty; the existing exclusive-lock probe must still pass | if the backup or checkpoint fails: stop, nothing changed |
| 7 | **Replace the live database only now** | move the live `rinaaz.db`, `-wal` and `-shm` as a unit into a kept `replaced-<timestamp>` folder (never deleted), atomically rename the staged file into place on the same volume, and make sure **no `-wal`/`-shm` of the old database remains next to the new file** (a stale WAL replayed onto a different database corrupts it) | any error: move the saved files back and report; the pre-replacement backup and the `replaced-<timestamp>` folder remain |
| 8 | **Confirm the application starts and serves correct data** | hash of the placed file equals the staged hash; `integrity_check`; schema equals the program's; the program is started (`start.ps1`), `/health` answers, and an owner read of the summary totals through the API equals the totals of step 5 | automatic rollback by the step-9 path, with the reason printed |
| 9 | **Rollback path (always available)** | `restore.ps1 -Name <pre-replacement backup>` (the same staged procedure) or moving the preserved `replaced-<timestamp>` files back; both paths are printed at the end of every run and kept until the owner deletes them | data entered after the replacement is lost on rollback unless exported first; the report says so |

**SQLite WAL notes.** In WAL mode committed data may exist only in the `-wal` file, so copying just `rinaaz.db` can silently lose it. Every copy of a live database therefore uses the backup API or follows a checkpoint; the main file and its `-wal`/`-shm` are always handled as a unit; the application is stopped before any replacement; a staged database is created in rollback-journal mode (single file) and the application switches it to WAL on its first connection (existing `make_engine`).

### F.2 Legacy-data strategy (no invented history)

* Every existing order becomes `status = 'legacy'` ("recorded before lifecycle tracking"). It stays in revenue by `order_date` exactly as today, so all historical reports are unchanged. It is **not** labelled Completed, because the system has no evidence of when, or whether, production finished.
* Legacy orders have no `estimate_snapshot`, no `final_*` fields, no material closeout; the screens show "recorded before tracking" instead of blanks that look like zeroes. Their cost stays the rate-based estimate, flagged as such.
* The owner may later mark an individual legacy order Completed (audited; completion date entered by the owner, default = order date) or leave it; there is no bulk conversion by default.
* Existing payments keep their rows; `purpose` defaults to `part`; credit rows stay credit.
* Existing estimates are not edited; their `inputs` lack `dim_v` (H.4).
* Existing payments get `orig_amount_paise` / `orig_job_id` back-filled from the first audit snapshot (C.4); changes already made by credit application or trimming are reconstructed from the audit log as `legacy_from_audit` adjustments, and any row that cannot be reconstructed is listed in the migration report instead of being guessed.
* Existing density (8.2) stays on material id 1; new materials are added by the owner.

### F.3 Phases

Each phase is independently releasable and leaves the application working. "Backup" below always means the verified pre-migration backup of F.1. Files are the files that would be touched; line numbers are from the audited commit.

| Phase | Scope | Files affected | Database changes | Main risks | Tests required | Rollback | Acceptance |
|---|---|---|---|---|---|---|---|
| 0 Hygiene | commit the pending regression test after owner approval, confirm the baseline suite is green on this commit, freeze the Excel golden vectors | `backend/tests/test_deleted_orders_cash.py`, `docs/VERIFICATION.md` | none | none | full backend + frontend + e2e baseline run (**this audit did not run them**) | n/a | baseline results recorded |
| 1 Migration safety | runner, staged migration and staged restore (F.1a), pre-replacement backup, dry run, cross-version restore, WAL handling | `db.py`, `backup.py`, `cli.py`, `ops/windows/update.ps1` + `restore.ps1`, new `migrations/`, `docs/OPERATIONS.md` | `schema_migrations` (new); first no-op migration 3 -> 4 | breaking existing restore or startup | migration unit tests on frozen fixtures, failure injection (fail mid-step -> DB unchanged), restore old/new/damaged backups, update drill, **failure injection at each of the nine restore steps (the live database is byte-identical after every refused or failed attempt)**, a WAL case (rows that exist only in `-wal` survive backup and replacement), a reconciliation mismatch blocks the swap | restore the pre-migration backup, previous program folder | dry run output matches; a v3 backup restores under the new program through the staged procedure; the live file is untouched until step 7 |
| 2 Height / Width | semantics, mapping, labels, exports, docs | `services.py:389`, `api/schemas.py`, `Estimator.tsx`, `estimateModel.ts`, `estimateFormat.ts`, `EstimateDetail.tsx`, `EstimatesList.tsx`, `Quotation.tsx`, `OrderForm.tsx`, `orderFormModel.ts`, `OrderDetail.tsx`, `OrdersList.tsx`, `exports.py`, `USER_GUIDE.md`, `API.md`, `DECISIONS.md`, fixtures/tests | none (JSON `dim_v` on new estimates) | swap of dimensions; stale labels in prints | exact-number conversion tests (e.g. height 72, width 48), print/export header tests, existing golden vectors unchanged, e2e estimate -> order | revert the commit (no data change) | every screen, print and export reads Height x Width; converted order shows the same numbers the estimate showed |
| 3 Order lifecycle + payments | status columns, `job_events`, confirm/start/complete/cancel, advances on non-final orders, payment reference/purpose, refunds, payment modes seed, lifecycle filters in dues/reports/lists | `models.py`, `db.py`/migrations, `services.py`, `payments.py`, `customers.py`, `reports.py`, `api/jobs.py`, `api/payments.py`, `api/schemas.py`, `api/serializers.py`, `api/dashboard.py`, `exports.py`, frontend orders/estimates/payments pages | columns on `jobs` and `payments` (including `orig_*`); `job_events`; `customer_refunds`; `credit_forfeitures`; `payment_adjustments`; guard and append-only triggers; unique partial index | touching the core money paths; counting pending orders as billed; legacy figures moving | all Part 10 cases (section G); legacy-figure identity test; payment cap rules for non-final orders; double-confirm and double-click tests; leak scan; **payment reconstruction and conservation tests; guard-trigger refusal test** | pre-migration backup + previous program | legacy numbers identical; advance on a pending order stays linked after the final bill; a cancelled order's advance becomes credit, a refund is a real transaction, a forfeiture needs the owner and a reason and nothing becomes income automatically; every in-place payment change has an adjustment record |
| 4 Suppliers, expenses, workers, salaries, drawings | new ledgers and screens; **capability layer** (C.13) | new modules (`permissions.py`, `suppliers.py`, `expenses.py`, `workers.py`, `drawings.py`), new API routers, `OWNER_ONLY_ROUTES` + route capability table + leak set extended, frontend pages | tables of C.6-C.9 (suppliers, supplier advances and allocations, expenses, `expense_revisions`, workers and the salary ledger, drawings) except purchase lines and stock | accounting definitions; worker access to expenses | per-ledger unit tests, payments-not-expenses tests, **salary anti-double-counting tests S1-S8**, salary/advance carry-forward tests, supplier advance allocation tests, **expense edit-history and worker-can-edit / worker-cannot-see-finance tests**, void/audit tests, 403 matrix, idempotency | pre-migration backup | the salary, supplier and expense amounts of D.8 reproduce to the rupee; a worker can create and edit expenses and receives no total, salary, supplier-rate, valuation, drawing or profit data |
| 5 Inventory | materials, items, opening stock, purchases, adjustments, shortage review | new `inventory.py`, `purchases.py`, API, frontend | tables of C.5 (items, movements, sessions, counts), purchase lines, `stock_shortages`, `stock_shortage_resolutions` | cost maths, shortage handling, unit mistakes | weighted-average tests with exact paise, opening-stock immutability, **shortage record/resolution/reversal tests (original record never edited)**, independent items test, low-stock | pre-migration backup | opening stock finalized once; stock reconciles to movements |
| 6 Job costing and offcuts | issue to job, closeout at completion, offcut return, scrap movements, damage (job vs general) | `inventory.py`, `services.py`, order UI | `job_material_closeouts`, `scrap_movements`, `offcut_records`, `offcut_valuation_events`, `leftover_classifications` | double counting; provisional status; irregular offcuts valued wrongly; silent movement between stock and scrap | issued = finished + offcut + scrap + unaccounted; offcut not charged; **irregular offcut never valued from its bounding rectangle; provisional until weighed; worker classifies, only the owner reclassifies, every correction audited**; scrap sale only revenue; damage counted once | pre-migration backup | D.8 material cost 3,168 reproduced |
| 7 Finance engine and dashboard | operating profit statement, cash flow, balances, dashboard widgets, exports | new `finance.py`, `reports.py`, `api/dashboard.py`, `exports.py`, finance pages | none | one number computed in two places | all reconciliation checks of D.9; provisional flags; worker dashboard leak scan | revert commit | D.8 statements and bridge reproduce exactly |
| 8 Attachments and recurring | receipts, recurring expense generation | `attachments`, `expenses.py` | `attachments`, `recurring_expenses` | database growth, file validation | type/size limits, backup contains attachments, idempotent generation | pre-migration backup | an attachment survives backup + restore |
| 9 Hardening and acceptance | route-table completeness for every new route, backup/restore of a populated v-latest, documentation, rehearsal on a disposable copy of the real data | tests, docs, ops scripts | none | gaps found late | full suites + Playwright workflows + restore rehearsal + migration dry run on a copy of the installed database | n/a | owner checklist signed |
| 10 (deferred) Immutable receipts | replace in-place credit/trim edits with receipt + allocation ledger | `payments.py`, reports, migrations | `payment_allocations` | very wide blast radius | full payment regression | pre-migration backup | **deferred**: not needed, the records of C.4 satisfy the history requirement (H.3) |

Phase dependencies: 1 before everything with a schema change; 3 before 6; 5 before 6; 3-6 before 7. Phases 2 and 4 are independent of each other.

---------------------------------------------------------------------------------------------------

## G. Testing strategy

All tests use temporary databases; none touches the installed database. Existing tests stay and must keep passing unchanged unless a business rule is deliberately replaced (then the change is listed in the phase's acceptance note).

| Class | What is covered |
|---|---|
| Unit | weight formula with unit conversion (inches/ft to mm), density snapshot, weighted-average maths with exact paise and remainder, salary period maths, bridge arithmetic, status transition table (allowed and forbidden), height/width mapping |
| Integration (API + DB) | confirm estimate (one live order only, customer reused, snapshot frozen), lifecycle transitions with `job_events`, payments on non-final orders, final bill after actual weight, cancel with each advance outcome, purchase -> stock -> issue -> closeout -> report, expense paid late, supplier partial payments, opening stock finalize once |
| Part 10 list | advance on a pending order; multiple payments; remaining balance; final bill after actual weight; partial and full payment; overpayment becomes credit; void with reason + audit; completed-but-unpaid appears in dues; cancelled order with advance; estimate -> order conversion without duplicating customer, details or payments; worker vs owner permissions; dashboard and report reconcile |
| Permissions | route table: every new route declares a capability (C.13), the build fails otherwise; 403 matrix; **a worker can create and edit expenses (200) and cannot open any `finance.view` route, salary, supplier, purchase-rate, valuation, drawing or report route (403)**; the `FORBIDDEN` leak set extended (C.13) and a recursive scan of every worker-reachable response including dashboard, inventory lists, expense lists, errors and exports; worker expense responses contain no totals or aggregates; expense entry capability does not grant finance capability; deactivating a user revokes access |
| Financial calculations | every D.9 identity; the D.8 example and every additional case reproduced to the paise; the profit-to-cash bridge equals the cash flow statement; no double counting (purchase, supplier payment/advance and salary payment not expensed; drawing not expense; collection not revenue; scrap sale once; damage once; reclassified offcut once) |
| Salary anti-double-counting | S1: inserting an expense with a payroll category is refused (service and trigger); S2: no link between salary rows and expenses; S3: a rogue payroll-category row inserted by raw SQL does not change the statement; S4: duplicate period refused, closed period immutable; S5: recovery and payment limits; S6: advances never reach the statement; salary payment creates no expense; recovery never changes salary cost; the Salaries/Bonuses lines equal the ledger |
| Payment history integrity | every in-place change (`apply_credit`, trim, order delete, order cancel) writes an adjustment; the guard trigger refuses an update without one; reconstruction from `orig_*` plus adjustments equals the current rows; conservation (customer collected unchanged by any adjustment); legacy back-fill from audit rows; append-only triggers refuse update/delete of adjustments |
| Inventory reconciliation | movements sum to on-hand; value reconciles; independent items (MS 2 mm vs 3 mm vs SS); offcut dimensions, material, thickness, weights, weight basis, irregular flag, origin job and issue movements and the valuation snapshot are preserved; **irregular offcut without a measured weight is valued 0 and provisional**; weight-share maths with rounding remainder; scrap not stock; shortage: attempted = covered + shortage, no cost invented, job provisional, each resolution action's ledger effect, original shortage row never changed, reversal restores provisional state; leftover classification by a worker at closeout, owner-only reclassification afterwards, no silent move, sold scrap cannot be reclassified; adjustments need reasons; low-stock per item |
| Migration | frozen v3 fixtures; guard and append-only triggers present after migration; migrate on a copy; row-for-row and total-for-total comparison; rerun is a no-op; step failure leaves the original untouched; pre-migration backup exists and verifies; dry run never opens the source for writing |
| Backup / restore | every table present in a backup; v-latest restore; v3 backup restores through the staged procedure (restore to a temporary database, migrate, validate, preserve, replace, confirm); a failure injected at each of the nine steps leaves the live database byte-identical; WAL-only commits survive; stale `-wal`/`-shm` never pair with a replaced file; newer-than-program refused; damaged refused; a reconciliation mismatch blocks the swap; rollback by the pre-replacement backup works; restored application serves identical report totals; attachments survive |
| End to end (Playwright, real backend, temp DB) | estimate -> confirm with advance -> start -> issue (short stock warning) -> complete with actual weight -> payments -> reports; purchase + supplier part-payments; expense + salary + advance recovery; worker session never receives restricted data; session expiry and offline banner unaffected |
| Operations drills | existing PowerShell drills re-run after phase 1 (update, restore, diagnose) |

---------------------------------------------------------------------------------------------------

## H. Business decisions

This section separates four kinds of statement so the owner is only asked what genuinely needs an answer.

### H.1 Confirmed business rules (stated or approved by the owner; not reopened)

| # | Rule |
|---|---|
| CR-1 | **Any authorized workshop user may create and edit expense entries.** Every edit keeps before/after values, the editor and the time; financial history is never silently deleted (voiding is owner-only with a reason). Expense entry is a separate permission from the Finance module (C.7, C.13) |
| CR-2 | Workers never receive operating profit, salary details, supplier purchase rates, inventory valuation, owner drawings or complete financial reports; this is enforced in the backend |
| CR-3 | The **salary ledger is the only source of salary expense**; bonuses are salary adjustments; salary payments reduce a liability and are not expenses; worker advances are receivables until recovered; ordinary expenses cannot duplicate payroll (C.8, D.6) |
| CR-4 | Workers may issue material even when recorded stock is insufficient; the shortage is recorded separately, no cost is invented, the affected job stays provisional, and only the owner reconciles it (C.5b, D.4) |
| CR-5 | **Weight-share valuation** of returned offcuts is the default; irregular offcuts are never valued from their bounding rectangle and are provisional until a reliable weight exists (C.5a) |
| CR-6 | Usable leftover returns to stock; small unusable offcuts become scrap; workers classify at closeout; the owner may correct later; every correction is audited and material never moves silently (C.5c, D.4 rule 10) |
| CR-7 | A cancelled order's advance becomes **customer credit**; a refund requires an actual refund transaction; forfeiture is an explicit owner decision with a reason; **nothing becomes income automatically** (D.2) |
| CR-8 | The payment system is **not rebuilt**; any in-place allocation change keeps immutable information (original amount and order, resulting amount and order, date, user, reason) and is covered by reconstruction tests (C.4) |
| CR-9 | The headline figure is called **operating profit**; statutory accounting, GST/tax, depreciation and other adjustments are outside this scope (top of document, D.1) |
| CR-10 | A restore never overwrites the live database and then migrates; it is staged, validated and only then swapped in, with WAL handled and a rollback path (F.1a) |
| CR-11 | From the original instructions: customers are billed on actual finished-piece weight; inventory is separate by material, thickness and size; reusable offcuts are inventory; suppliers bill per kg or per sheet and may be paid in instalments; offcut, scrap, finished and billable weights are never mixed; scrap is revenue only when sold; legacy orders are not blindly marked Completed |

### H.2 Recommended defaults (safe to implement as written; the owner can change them later)

| # | Default | Why it is safe | If the owner prefers otherwise |
|---|---|---|---|
| RD-1 | **Revenue is recognised when an order is completed and its final bill is set**; legacy orders keep revenue on their order date | unfinished jobs are not counted as earned; no historical figure moves | recognising at order date would overstate profit while work is unfinished |
| RD-2 | **Weighted average cost per inventory item** (D.4) | simple to audit; offcuts do not need cost layers | FIFO needs cost layers that split and merge when sheets are cut |
| RD-3 | **Freight and other purchase charges are added to the stock cost**, shared pro rata to line amounts | cost per sheet is the true landed cost | expensing them lowers sheet cost and raises operating expenses |
| RD-4 | **Reclassification corrections are dated in the period of the correction** (closed jobs are not restated) | final figures never change | restating would move already-reported months |
| RD-5 | A mid-month salary raise applies from the **next generated period**; the owner can add an adjustment with a note | no pro-rating rule needed | pro-rating adds a daily rule and rounding |
| RD-6 | Legacy orders stay "recorded before tracking"; the owner may convert them one by one | no invented production dates | a bulk conversion would invent history |
| RD-7 | Opening-stock items whose purchase cost is unknown are entered **unpriced and provisional** until the owner supplies a cost | no cost is invented (the CR-4 principle) | an estimated cost can be entered at once and is labelled as an estimate |
| RD-8 | New materials (mild steel, stainless steel, aluminium) are created by the owner with the densities he chooses; the existing "Steel" 8.2 is kept | the application ships no density the owner did not choose | none |
| RD-9 | All login accounts with the worker role have the same capabilities; access is revoked by deactivating the account | simplest permission model that satisfies CR-1 and CR-2 | per-user switches are deferred (H.3) |
| RD-10 | Expense attachments are stored inside the database (size-capped) | the existing backup then covers them | files on disk would need a second backup mechanism |
| RD-11 | Recurring expenses are created by an explicit button, not a hidden background job | nothing is booked unseen | an automatic job needs a scheduler and a failure plan |

### H.3 Deferred features (not in the first release; limitation stated)

| # | Deferred | Limitation until built |
|---|---|---|
| DF-1 | Rebuilding payments as immutable receipts plus an allocation ledger | in-place changes remain, with the immutable adjustment records and reconstruction tests of C.4 |
| DF-2 | Per-user capability overrides | all worker accounts share one capability set (RD-9) |
| DF-3 | Refund of a supplier advance by the supplier | an unusable advance stays visible on the supplier account; it is neither income nor expense |
| DF-4 | Pro-rata salary for a part month | a raise applies from the next period (RD-5) |
| DF-5 | Measuring the true area of irregular offcuts | such offcuts are valued by measured weight only; without it they stay provisional |
| DF-6 | Worker self-service view of their own salary | salary data is owner-only |
| DF-7 | Statutory accounting, GST/tax, depreciation, provisions, double-entry ledger | the statement is a management operating-profit report only |

### H.4 Genuinely unresolved decisions (need the owner)

| # | Decision | Why it matters | Safest default | If chosen differently |
|---|---|---|---|---|
| UD-1 | **Bill rounding (P-1) and profit from the rounded bill (P-2)** are still provisional from earlier work | changes the paise of every bill and every margin | half-up to whole rupees, profit from the rounded bill (as today) | one function (`calc.round_rupees`) plus its pinned tests |
| UD-2 | **Meaning of existing estimates, only if real ones exist** when the Height/Width change is made: was "Side A" typed as the width? (The old conversion made Side A the order width.) | decides how old estimates are labelled; totals do not change | A = Height, B = Width from now on; existing orders and estimates are not edited; an old estimate shows "entered before the Height/Width change - check the sizes before ordering" | if A was width for old estimates they are flagged once; no money figure changes |

No other question remains open: every other point in this document is confirmed (H.1), defaulted (H.2) or deferred (H.3).

---------------------------------------------------------------------------------------------------

## I. Recommended implementation order

1. **Phase 0** - confirm the baseline is green (run the existing suites once; this audit did not) and decide about committing the pending regression test.
2. **Phase 1 - migration safety first.** Nothing else may change the schema until backup-before-migrate, dry run, the staged restore/upgrade procedure with WAL handling (F.1a), failure behaviour and cross-version restore are proven on disposable copies.
3. **Phase 2 - Height/Width.** Small, no schema change, removes a silent dimension risk before more screens depend on it.
4. **Phase 3 - order lifecycle and payments.** Everything else (inventory issue, costing, profit) hangs off an order that can be pending, in progress, completed or cancelled.
5. **Phase 4 - suppliers, expenses, workers, salaries, drawings.** Independent ledgers; they feed the profit statement.
6. **Phase 5 - inventory** (opening stock, purchases, adjustments).
7. **Phase 6 - job costing and offcuts** (issue, closeout, scrap, damage).
8. **Phase 7 - finance engine and dashboard.** Accounting correctness is verified against the D.8 example and the D.9 checks before any cosmetic work.
9. **Phase 8 - attachments and recurring expenses.**
10. **Phase 9 - hardening and acceptance** on a disposable copy of the real data, then the upgrade of the live installation as a backed-up, observed step with the previous program kept for rollback.

Data safety and accounting correctness come before every dashboard widget: the finance screens in phase 7 are read-only views over ledgers already proven in phases 3-6.
