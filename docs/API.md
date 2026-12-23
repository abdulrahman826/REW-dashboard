# API contract v2 (source of truth for backend tasks and the frontend)

Base path `/api`. JSON in and out. Auth: signed session cookie set by `POST /api/login`. Errors are `{"detail": "..."}` with: 401 not logged in/expired, 403 wrong role, 404 not found, 409 conflict, 422 invalid input, 429 too many logins or password attempts (with `Retry-After`), 503 backups not configured. Roles: `owner`, `assistant`.

**Two 422 shapes.** (1) A request that fails validation (body, query or path: missing field, wrong type, out of range, too long) returns `{"detail": "<first problem>", "errors": [{"field": "pieces", "message": "must be at least 1"}, ...]}`; `detail` is `"<field>: <message>"` of the first entry, `field` is the last name in the error location (body/query prefix removed; `body` when the whole body is unreadable), messages are short plain words ("is required", "must be a valid number", "must be a valid date (YYYY-MM-DD)", "must be at least N", "must be at most N characters") and the submitted value is never echoed. (2) A rule the server checks after parsing (unknown payment mode, rates not set, range reversed, ...) returns only `{"detail": "..."}`. Clients should show `detail` and may use `errors[].field` to mark inputs. An unauthenticated request gets 401 before any validation runs.

**Sessions are stateless signed cookies.** `POST /logout` clears the browser's cookie but cannot revoke a copy of it, which stays valid until it expires (`RINAAZ_SESSION_HOURS`); changing a password or deactivating a user does end every session of that user.

Conventions: money is integer **paise** in fields named `*_paise` (and whole rupees in `amount_rupees` where the existing contract has it). Weights/dimensions/rates are JSON numbers. Dates are `YYYY-MM-DD`; timestamps ISO-8601 UTC. Lists that can grow return `{"items": [...], "total": N}` and accept `limit` (1-1000, default 50) and `offset`.

**Owner-only data** (never in any assistant response, including estimates, lists, exports, audit and errors): profit, margin, sheet cost, `sheet_cost_per_kg`, `scrap_per_kg`, scrap value, `material_cost`, `est_scrap_value`, `margin_incl_est_scrap`, `rates_source`, density edits.

## Auth and session
| Method Path | Role | Body / query | Response |
|---|---|---|---|
| `POST /login` | any | `{username,password}` | `{id, username, role, expires_at}`; 429 + `Retry-After` after 5 failures / 10 min per username+IP |
| `POST /logout` | any | - | `{ok:true}` |
| `GET /me` | user | - | `{id, username, role, expires_at}` |
| `POST /me/password` | user | `{current, new}` (new 8-128 chars) | `{ok:true}`; 422 if current wrong; 429 + `Retry-After` after repeated wrong current passwords (same throttle as login) |
| `GET /health` | none | - | `{status:"ok", schema_version}` (no data) |

Session lifetime: `RINAAZ_SESSION_HOURS` (default 12), absolute from login; after that 401.

## Reference data and settings
| Method Path | Role | Notes |
|---|---|---|
| `GET /reference` | user | `{density, thickness_mm:[...], payment_modes:[{id,name}], business:{name,address,phone,quote_footer}, rates_configured:bool, rounding:"half-up (provisional)"}`; active items only |
| `GET /settings` | owner | `{density, business:{...}, default_sheet_cost_per_kg, default_scrap_per_kg, thickness:[{id,mm}], payment_modes:[{id,name,active}], session_hours, backup_dir}` |
| `PUT /settings` | owner | partial `{density?, business?:{...}, default_sheet_cost_per_kg?, default_scrap_per_kg?}`; each changed key audited; returns the full settings object (same shape as `GET /settings`) |
| `POST /settings/thickness` `{mm}` / `DELETE /settings/thickness/{id}` | owner | unique positive mm |
| `POST /settings/payment-modes` `{name}` / `PATCH /settings/payment-modes/{id}` `{name?,active?}` | owner | never deletes (history keeps the name) |
| `GET /users` -> `[{id,username,role,active,created_at}]` / `POST /users` `{username,password,role:"assistant"}` / `PATCH /users/{id}` `{active?,password?}` | owner | cannot deactivate yourself or the last active owner; passwords 8-128 chars; passwords never returned |

## Customers
| Method Path | Role | Notes |
|---|---|---|
| `GET /customers?q&limit&offset` | user | `{items:[{id,name,phone,place,outstanding_paise,credit_paise,open_orders,orders}], total}` sorted by name; merged-away customers hidden |
| `POST /customers` `{name,phone?,place?}` | user | create or update contact (audited) -> `{id,name}`; status **200** (not 201) whether it created or updated; name 1-120 chars, phone <= 32, place <= 80 |
| `GET /customers/{id}` | user | `{id,name,phone,place,notes,invoiced_paise,collected_paise,outstanding_paise,credit_paise, open_orders:[job_out], recent_orders:[job_out] (latest 10), payments:[payment_out] (latest 50 incl. voided), merged_into}`; `merged_into` is null, or the target id for a merged-away customer (visible to the owner only, 404 for the assistant) |
| `PATCH /customers/{id}` `{name?,phone?,place?,notes?}` | user | 409 if the new name equals another customer (message suggests merging); audited |
| `POST /customers/{id}/merge` `{into_id}` | owner | moves orders, payments, estimates, refunds and kept credit; source hidden; -> `{moved:{orders,payments,estimates,refunds,kept_credit}}` |
| `POST /customers/{id}/apply-credit` | user | applies unallocated credit to oldest open orders -> `{applied_paise, payments:[payment_out]}`; 404 for a merged-away customer |

`outstanding_paise` = sum over the customer's live orders of (amount - payments linked to that order, floor 0). `credit_paise` = sum of unlinked, non-voided payments. They are **not netted**.

## Orders (`job_out`)
`job_out` (all roles): `id, order_no, kind ('cut'|'extra_cutting'), customer_id, customer, order_date, width_in, height_in, thickness_mm, pieces, weight_kg, price_per_kg, density, amount_rupees, payment_mode_id, status ('PAID'|'DUE'|'OPEN'), paid_paise, due_paise, notes, sheet_weight_kg, waste_kg, negative_waste, estimate_id, created_at, lifecycle ('legacy'|'pending'|'in_progress'|'completed'|'cancelled'), expected_amount_rupees, advance_paise, confirmed_at, started_at, completed_at, cancelled_at, cancel_reason, final_weight_kg, final_price_per_kg, dim_v`. `status` is PAID/DUE for a billed order (legacy, completed) and **OPEN** while there is no bill yet (pending, in progress) or the order was cancelled; such an order has `amount_rupees` 0, owes nothing, and `advance_paise` is the money held on it. Owner additionally: `sheet_cost_per_kg, scrap_per_kg, sheet_cost, margin, est_scrap_value, excel_profit, rates_source ('entered'|'default'), bill_adjustment_rupees, bill_note, estimate_snapshot` (cost fields are null until the order is billed). (`margin` = amount - sheet cost; `est_scrap_value` = waste x scrap rate, **unrealized**; `excel_profit` = margin + est_scrap_value, label "Excel-style profit".)

| Method Path | Role | Notes |
|---|---|---|
| `POST /jobs` | user | body: `customer_name, order_date?, width_in, height_in, thickness_mm, pieces, weight_kg (measured), price_per_kg, payment_mode_id?, paid? , estimate_id?, notes?` plus, **owner only**, `sheet_cost_per_kg?, scrap_per_kg?, density?`. Omitted rates -> owner defaults (`rates_source=default`); defaults unset -> 422. Assistant sending any owner-only field -> 403 |
| `POST /jobs/extra` | user | `{customer_name, order_date?, amount_rupees, payment_mode_id?, paid?, notes?}` |
| `GET /jobs?q&status&lifecycle&start&end&customer_id&kind&rates_source&sort&order&limit&offset` | user | `q` matches customer name or order number; `status` PAID\|DUE (billed orders only) or OPEN (no bill yet); `lifecycle` one of the five stages; `sort` in `order_date,order_no,amount`; `rates_source` owner-only filter -> `{items,total}` |
| `GET /jobs/{id}` | user | `job_out` + `payments:[payment_out]` |
| `PATCH /jobs/{id}` | user | cut orders: any of order_date,width_in,height_in,thickness_mm,pieces,weight_kg,price_per_kg,payment_mode_id,notes; owner-only: density,sheet_cost_per_kg,scrap_per_kg (setting rates sets `rates_source=entered`). Extra cutting: order_date, amount_rupees, payment_mode_id, notes. `null` is ignored for every field except `notes` and `payment_mode_id`, which it clears. `customer_name` is 1-120 chars and `notes` <= 500 on create |
| `POST /jobs/{id}/delete` `{reason}` (1-500 chars) | owner | payments detach to customer credit (D-4) |
| `GET /jobs/{id}/history` | owner | audit rows for this order -> `{items:[audit row], total}` |
| `GET /jobs/{id}/events` | user | the order's life, oldest first: `{items:[{id, at, user, kind ('confirmed'\|'status'\|'bill_changed'\|'spec_change'\|'note'\|'cancelled'), from_status, to_status, details}], total}` (no cost or margin in `details`) |
| `POST /jobs/{id}/start` | user | pending -> in progress; 422 naming the reason for any other state |
| `POST /jobs/{id}/complete` `{final_weight_kg, final_price_per_kg?, bill_adjustment_rupees?, bill_note?, completed_on?}` | user | in progress -> completed: sets the final bill (weight x price, whole rupees, plus the adjustment). An adjustment is **owner only** (403 for a worker) and needs a note. Advances stay linked; cash above a lower bill becomes credit. `PATCH /jobs/{id}` on a pending or in-progress order accepts only order_date, sizes, thickness, pieces, price_per_kg, payment_mode_id, notes (each spec change is an event); a cancelled order cannot be edited |
| `POST /jobs/{id}/adjust-bill` `{adjustment_rupees, note?}` | owner | completed cut order: a whole-rupee discount (negative) or extra charge on the calculated bill; **replaces** any earlier one, 0 removes it, a note is required when not 0, the bill cannot go below 0; payments above a lowered bill become customer credit; writes a `bill_changed` event and an audit row -> the order |
| `POST /jobs/{id}/cancel` `{reason}` | owner | pending or in progress -> cancelled; advances become customer credit -> the order plus `advance_to_credit_paise` |
| `POST /jobs/{id}/mark-completed` `{completed_on?}` | owner | a legacy order -> completed; nothing else changes |
| `GET /jobs/prefill` | owner | `{sheet_cost_per_kg, scrap_per_kg, source:"last_order"\|"settings"\|null, from_order_no}` |

## Payments (`payment_out`: `id, customer_id, customer, job_id, order_no, paid_on, amount_paise, mode_id, mode, note, reference, purpose ('advance'|'part'|'final'|'credit'), voided, void_reason, created_at, created_by`)
| Method Path | Role | Notes |
|---|---|---|
| `POST /payments` `{customer_id, amount_rupees, paid_on?, mode_id?, job_id?, note?, reference?}` | user | status **201**; 404 for an unknown or merged-away customer; with `job_id`: capped at what the order owes (an order without a bill yet takes an advance up to its estimate; a cancelled order takes none), excess becomes credit (D-3); without: settles oldest open orders first, remainder credit -> `{payments:[payment_out], credit_created_paise}` |
| `GET /payments?customer_id&job_id&start&end&include_voided&limit&offset` | user | `{items,total}` newest first |
| `POST /payments/{id}/void` `{reason}` | owner | D-5; returns the updated `payment_out` (voided) |
| `GET /dues?limit&offset` | user | `{items:[{customer_id,name,phone,outstanding_paise,credit_paise,oldest_due_date,open_orders}], total, total_outstanding_paise, total_credit_paise}` `items` are customers with outstanding > 0 (`total`, `total_outstanding_paise` cover all of them); `total_credit_paise` is the credit held for **all** customers |

## Estimates
| Method Path | Role | Notes |
|---|---|---|
| `POST /calc/order` | user | same inputs as `POST /jobs` (rates optional) -> `{sheet_weight_kg, amount_rupees, waste_kg, negative_waste}` (+ owner: `sheet_cost, margin, est_scrap_value, excel_profit`) |
| `POST /calc/estimate` | user | **assistants get 422 ("default rates have not been set by the owner") here and on `POST /estimates` until the owner has saved the default rates** (the frontend should gate on `rates_configured` from `GET /reference`); `{pieces, height_in, width_in, thickness_mm, sell_per_kg, loss_share=0.3}` (the sizes were `side_a_in` / `side_b_in` before the Height / Width change; those names are no longer accepted) plus owner-only `density?, sheet_cost_per_kg?, scrap_per_kg?` -> `{total_weight_kg, usable_weight_kg, loss_weight_kg, sell_value}` (+ owner: `material_cost, margin, est_scrap_value, margin_incl_est_scrap`); `POST /calc/estimate` also returns `pieces` and `weight_per_sheet_kg` (total / pieces), which a saved estimate does not store |
| `POST /estimates` | user | same body + `customer_name?, note?` -> `estimate_out` |
| `GET /estimates?q&limit&offset` | user | `{items:[estimate_out], total}` with `converted_order_no` or null |
| `GET /estimates/{id}` | user | `estimate_out` = `{id, customer_id, customer, created_at, inputs, results, note, converted_order_no}` (assistant: masked) |
| `GET /estimates/{id}/order-draft` | user | `{customer_name, width_in, height_in, thickness_mm, pieces, price_per_kg, estimate_id, forecast_weight_kg, legacy_sizes}`; weight must be measured and entered (D-11). `legacy_sizes` is true for an estimate saved before the Height / Width change (its inputs hold `side_a_in` / `side_b_in`, no `dim_v`): the draft keeps the mapping that estimate always had (A = width, B = height) and the form tells the user to check the sizes |

## Scrap sales (owner)
`POST /scrap-sales {sold_on, weight_kg > 0, amount_rupees >= 1 (whole rupees), buyer?, note?}` -> `scrap_sale_out` (201); `GET /scrap-sales?start&end&include_voided&limit&offset` -> `{items:[scrap_sale_out], total, total_weight_kg, total_amount_paise}` newest first, voided sales hidden unless `include_voided`, the two totals cover the whole range (not just the page) and never include voided sales; `POST /scrap-sales/{id}/void {reason}` (soft, reason required, voiding twice -> 422; returns the updated `scrap_sale_out`). `scrap_sale_out {id,sold_on,weight_kg,amount_paise,buyer,note,voided,void_reason}`. All owner only and audited (entity `scrap_sale`).

## Reports and dashboard
All report endpoints: owner. Range is `start <= date < end` (end exclusive).
- `GET /reports/summary?start&end` (422 when `end <= start`, like series) -> `{orders, billed_paise, collected_paise, outstanding_now_paise, credit_now_paise, paid_on_period_orders_paise, due_on_period_orders_paise, margin (billed orders, excl. scrap), scrap_sold {weight_kg, amount_paise}, est_unsold_scrap_value (not counted; each order's contribution is clamped at 0, so an order whose measured weight exceeds its sheet weight adds nothing), est_scrap_weight_kg, scrap_on_hand_kg, profit (= margin + scrap_sold amount in rupees), sheet_weight_kg}`. Legacy keys `income_paise, paid_paise, due_paise` remain (= billed, paid_on_period_orders, due_on_period_orders).
- `GET /reports/series?granularity=day|week|month&start&end` -> `[{period_start, period_end, orders, billed_paise, collected_paise, margin, scrap_sold_paise, profit}]` (zero-filled, no gaps). `week` = 7-day buckets counted from `start`; `month` = calendar months, the first bucket being the month containing `start`. The first and last bucket are clipped to `[start, end)`, so the rows always add up to `/reports/summary` for the same range. 422 when `end <= start`, an unknown granularity, or more than 2000 periods.
- `GET /reports/daily?date` -> `{date, summary, orders:[job_out], payments:[payment_out], scrap_sales:[scrap_sale_out]}`: live orders by `order_date`, non-voided payments by `paid_on`, non-voided scrap sales by `sold_on`; `summary` is the summary of that one day.
- `GET /reports/weekly?start&weeks` and `GET /reports/monthly?year` keep their v1 shape (`profit`, `income_paise`).
- `GET /dashboard` (today = the server's local date; `month` = current calendar month to date; `series_weekly` = the last 8 Monday-start calendar weeks including the current, full, week; `recent_orders` = newest 10; `rates_to_review` = live cut orders with `rates_source=default`) -> owner: `{today:{orders,billed_paise,collected_paise}, month:{summary...}, outstanding_total_paise, credit_total_paise, rates_to_review, series_weekly:[last 8 weeks], recent_orders:[job_out], top_dues:[5]}`; assistant: `{today:{orders,billed_paise,collected_paise}, outstanding_total_paise, recent_orders, top_dues}` with no margin/profit/scrap fields at all.

## Exports (owner), `Content-Type: application/vnd.openxmlformats-officedocument.spreadsheetml.sheet`, `Content-Disposition: attachment; filename=...`
`GET /export/orders.xlsx` (same filters as `/jobs`, no paging), `/export/dues.xlsx`, `/export/payments.xlsx` (filters as `/payments`), `/export/report.xlsx?start&end&granularity`, `/export/customer/{id}.xlsx` (statement). The orders export's "Est. unrealized scrap value" total sums only the orders above 0 (same clamp as the reports). Header row, real numeric cells (not text), rupee columns in rupees with 2 decimals, a totals row where meaningful. Financial columns are owner-only; assistants get 403 on every export. Filenames are `<name>-YYYYMMDD.xlsx` (ASCII; statements `statement-<customer>-YYYYMMDD.xlsx`). `/export/payments.xlsx` hides voided payments unless `include_voided=true` (then they are marked in a Voided column and left out of the total). The statement has no cost/margin/scrap columns. User-typed text is always stored as text, never as a formula.

## Audit (owner)
`GET /audit?entity&entity_id&user_id&action&start&end&limit&offset` (`start` inclusive and `end` exclusive are dates in the **server's local timezone**; `at` is UTC) -> `{items:[{id,at,user,entity,entity_id,action,before,after,changes:[{field,before,after}]}], total}`; newest first. Entities: job, payment, customer, estimate, scrap_sale, setting, user, backup.

## Backups (owner)
`GET /backups` -> `[{name,created_at,size_bytes,sha256,verified,schema_version}]`; `POST /backups` -> 201 and the new item (integrity-checked), plus `copy_error` when the backup was made but the copy to the second folder failed; 503 when backups are not configured; `GET /backups/{name}/download` (file); restore is offline only (see docs/OPERATIONS.md). A download is written to the audit log (entity `backup`, action `download`, name only).

## Estimates: confirm, customer refunds and forfeitures (phase 3)
| Method Path | Role | Notes |
|---|---|---|
| `POST /estimates/{id}/confirm` `{customer_name?, order_date?, notes?, advance?:{amount_rupees, paid_on?, mode_id?, reference?, note?}}` | user | **requires `Idempotency-Key`** (422 without). Creates a pending order (amount 0) and the advance, in one transaction -> 201 `{order: job_out, payments:[payment_out]}`; 409 when the estimate already has a live order; `customer_name` only when the estimate has no customer |
| `GET /customers/{id}/credit-moves` | owner | `{refunds:[...], forfeitures:[...]}` including voided ones |
| `POST /customers/{id}/refunds` `{amount_rupees, reason, refunded_on?, mode_id?, reference?, origin_job_id?}` | owner | **requires `Idempotency-Key`**. A real payout of credit (cash out); 422 above the credit held |
| `POST /customers/{id}/forfeitures` `{amount_rupees, reason, decided_on?, origin_job_id?}` | owner | **requires `Idempotency-Key`**. The credit becomes the shop's income (reason required) |
| `POST /refunds/{id}/void`, `POST /forfeitures/{id}/void` `{reason}` | owner | the money counts as credit again |

`GET /customers/{id}` also returns `refunded_paise` and `forfeited_paise`; `credit_paise` = unlinked payments - refunds - forfeitures. `GET /reports/summary` also returns `refunded_paise` (cash out) and `forfeited_paise` (other income) for the period; `orders` and `billed_paise` count billed orders only.

## Idempotency (money-creating POSTs)
`POST /payments`, `/jobs`, `/jobs/extra`, `/scrap-sales`, `/salary-periods/{id}/adjustments`, `/salary-periods/{id}/recoveries` and `/supplier-advances/{id}/allocations` accept an optional `Idempotency-Key` header (`POST /estimates/{id}/confirm` and the customer refund and forfeiture routes **require** it) (any string up to 200 characters; the web app sends a UUID per submit attempt and reuses it when the user retries the same unchanged form). The first request runs normally and its (role-masked) reply is stored with the key in the same transaction as the write. The same key from the same user on the same route with the same body returns the stored reply and status with `Idempotency-Replayed: true` and writes nothing; the same key with a different body, route or user is `422 key reused with different request`. A failed request stores nothing. Keys expire after 24 hours (purged on the next keyed write). Without the header nothing changes.

## Static
Everything outside `/api` serves the built frontend (`RINAAZ_FRONTEND_DIST`, normally `frontend/dist`); only `GET`/`HEAD` (other methods -> 405).
- `/assets/*` comes from `<dist>/assets` with `Cache-Control: public, max-age=31536000, immutable`; a missing asset is 404 (never `index.html`). Paths are resolved and must stay inside that folder (no `..`, backslash, drive colon or NUL).
- Every other non-`/api` path returns `index.html` with `Cache-Control: no-cache`, so client-side routes survive a refresh. Other files in the dist root (e.g. a favicon) are not served individually.
- Any `/api/...` path that matches no route returns JSON `404 {"detail":"Not Found"}`, never `index.html`.
- When the dist folder or its `index.html` is missing, `/` returns 503 with a small page "Frontend not built - run the build" (any other non-`/api` path is a plain 404) and `/api/*` keeps working; a build made later is picked up without a restart.
- Headers on every response, HTML and API alike: `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: same-origin`. Every `/api` response also has `Cache-Control: no-store` (file downloads set their own).

## Suppliers, expenses, workers and salaries, drawings (phase 4)

Money amounts in request bodies are `amount_rupees` (a decimal with at most two places; send a string). Responses carry `*_paise` integers. Every POST below that records money needs an `Idempotency-Key` header (missing: 422). Voids take `{"reason": "..."}` and are soft; the row stays with `voided: true`. Capability names are those of `rinaaz/permissions.py`.

**Owner only** (`suppliers.manage`, `workers.manage`, `salary.manage`, `drawings.manage`, `expenses.void`, `expenses.manage_categories`, `expenses.history`): a worker gets 403 on all of these.

| Route | Purpose |
|---|---|
| `GET/POST /suppliers`, `GET/PATCH /suppliers/{id}` | list with balances (`outstanding_paise`, `overdue_paise`, `advance_remaining_paise`, `net_paise`); the account (bills with status `unpaid/part/paid/overdue/void`, payments, advances with `remaining_paise`, allocations); PATCH deactivates (`active: false`) |
| `GET/POST /purchases`, `POST /purchases/{id}/void` | bills (`supplier_id, invoice_no, purchase_date, bill_total_rupees, due_date?, additional_charges_rupees?`); `?supplier_id=&open_only=` |
| `POST /purchases/{id}/payments`, `POST /supplier-payments/{id}/void` | pay a bill (never above its outstanding) |
| `POST /suppliers/{id}/advances`, `POST /supplier-advances/{id}/void`, `POST /supplier-advances/{id}/allocations` `{purchase_id, amount_rupees}`, `POST /advance-allocations/{id}/void` | advances and applying them to a bill of the same supplier |
| `POST /expense-categories`, `PATCH /expense-categories/{id}` | add, rename, switch off (payroll headings refused) |
| `GET /expenses/payroll-lookalikes` | entries whose description looks like salary/wage/bonus/incentive/advance |
| `POST /expenses/{id}/void`, `POST /expense-payments/{id}/void` | void an entry or one of its payments. An entry with live payments is refused (422): void those first, as for supplier bills |
| `GET/POST /workers`, `GET/PATCH /workers/{id}`, `POST /workers/{id}/salary` | profiles; a salary change adds a history row. `PATCH {left_on, active}` marks a worker as left (`active:false`; hidden from the default list, no salary generated for later months) or back (`left_on:null, active:true`); history is never erased |
| `POST /workers/{id}/advances`, `POST /worker-advances/{id}/void` | advances to a worker |
| `POST /salary-periods/generate` `{period: "2026-11"}`, `GET /salary-periods?period=`, `GET /salary-periods/{id}`, `POST /salary-periods/{id}/close` | the monthly salary lines; figures: `base, bonus, incentive, deduction, recovered, paid, cost, payable, outstanding` (paise) |
| `POST /salary-periods/{id}/adjustments` `{kind: bonus|incentive|deduction, amount_rupees, reason}`, `POST /salary-adjustments/{id}/void` | adjustments |
| `POST /salary-periods/{id}/recoveries`, `POST /advance-recoveries/{id}/void` | take an advance back from a month |
| `POST /salary-periods/{id}/payments`, `POST /salary-payments/{id}/void` | pay salary |
| `GET/POST /drawings`, `POST /drawings/{id}/void` | owner drawings; the list returns `total_paise` of live rows |

**Owner and worker** (`expenses.write`):

| Route | Purpose |
|---|---|
| `GET /expense-categories` | owner: all 19 with `kind`, `active`, `entries`; worker: `{id, name}` of the active ordinary ones |
| `GET /expenses` | `?start=&end=&category_id=&unpaid=&due_within_days=&q=&job_id=&include_voided=` (owner only for voided). Worker: `{items, total}`. **Owner also gets `totals` `{amount_paise, paid_paise, unpaid_paise}`** over every matching row |
| `POST /expenses` | `expense_date, category_id, description, amount_rupees, vendor?, due_date?, job_id?, paid?: {paid_on?, mode_id?, reference?}`; reply carries `warnings` (payroll-looking text). `supplier_id` is owner only (worker: 403) |
| `GET /expenses/{id}`, `PATCH /expenses/{id}` | detail with payments (owner: also `revisions`); PATCH changes only the fields sent and an optional `reason`; a real change stores a revision |
| `POST /expenses/{id}/payments` | a cash payment against an expense (never above what is unpaid) |

A worker's expense response has: `id, expense_date, category(_id), description, amount_paise, vendor, due_date, job_id, order_no, paid_paise, status, version, created_by, created_at, updated_by, updated_at, voided`. It never contains a total, a supplier, a revision or any salary, drawing or profit key.

## Inventory, material for orders, finance, receipts (phases 5 to 8)

Cash-event and stock POSTs need an `Idempotency-Key` (missing: 422). Quantities are whole sheets; weights are kg; money is `*_paise`. Capability names are those of `rinaaz/permissions.py`.

**Inventory (`inventory.view_qty` for everyone; the rest owner only: `inventory.adjust`)**

| Route | Purpose |
|---|---|
| `GET /inventory/items` | `?q=&low_only=&material_id=&include_inactive=`. Worker: `id, label, material, thickness_mm, length_in, width_in, kind, on_hand, min_stock_qty, low, active`. Owner adds `value_paise, average_cost_paise, unpriced_qty, irregular` and `total_value_paise` |
| `GET /inventory/items/{id}` | the same item; the owner also gets its last 100 `movements` |
| `POST /inventory/items`, `PATCH /inventory/items/{id}` | owner: a new item; low-stock level; switch off (only at zero stock) |
| `GET /inventory/materials`, `POST /inventory/materials`, `POST /inventory/materials/{id}/density`, `PATCH /inventory/materials/{id}` | owner: materials; a density change affects new calculations only (history kept) |
| `GET /inventory/movements` | owner: `?item_id=&type=&start=&end=` the ledger |
| `POST /inventory/adjustments` | owner: `{item_id, kind: plus\|minus\|damage_general, qty, reason, unit_cost_rupees?}` |
| `POST /inventory/counts`, `GET /inventory/counts[/{id}]` | owner: a physical count; each difference needs a reason |
| `GET/POST /inventory/opening`, `PUT /inventory/opening/{id}/lines`, `POST /inventory/opening/{id}/finalize` | owner: the opening stock (a draft, then final once) |
| `GET/POST /purchases/{id}/lines` | owner: the sheets of a supplier bill (`item_id, billing_unit kg\|sheet, billed_qty, unit_price, received_sheets, line_amount_rupees?, weight_measured_kg?`); they go into stock at landed cost |

**Material for an order**

| Route | Who | Purpose |
|---|---|---|
| `GET /jobs/{id}/material` | owner, worker | sheets issued, shortages, closeout. Cost keys (`issued_cost_paise`, `material_cost_paise`, `offcuts` ...) are the owner's only |
| `POST /jobs/{id}/issue` `{item_id, qty}` | owner, worker | never blocked; the reply says how much was covered and warns about a shortage |
| `POST /jobs/{id}/damage` `{item_id, qty, reason}` | owner, worker | damaged material charged to the order |
| `POST /jobs/{id}/closeout` `{finished_weight_kg, leftovers: [{kind: offcut\|scrap, ...}]}` | owner, worker | once per order; an offcut gives `source_item_id, length_in, width_in, irregular, weight_measured_kg` |
| `GET /inventory/shortages`, `POST /inventory/shortages/{id}/resolve`, `GET /inventory/offcuts`, `POST /inventory/offcuts/{id}/weigh`, `GET /inventory/needs-review` | owner (`shortage.resolve`) | review |
| `POST /inventory/offcuts/{id}/to-scrap`, `POST /jobs/{id}/scrap-to-offcut` | owner (`inventory.reclassify`) | corrections, always with a reason |

**Finance (owner only, `finance.view`)**

| Route | Purpose |
|---|---|
| `GET /finance/statement?start&end` | the operating profit statement for `[start, end)` (at most five years): `revenue_paise, material_cost_paise, direct_job_costs_paise, gross_profit_paise, scrap_revenue_paise, other_income_paise, operating_expenses{...}, operating_profit_paise, owner_drawings_paise, retained_paise, provisional, provisional_reasons` |
| `GET /finance/cash-flow?start&end` | cash `in` / `out`, `net_paise` and the `bridge` from operating profit with `unreconciled_paise` (0 when everything reconciles) |
| `GET /finance/balances` | customers owe and hold, supplier payable and overdue, supplier advances, salary payable, worker advances, unpaid expenses, stock value, work in progress |

**Receipts and recurring expenses**

| Route | Who | Purpose |
|---|---|---|
| `GET/POST /expenses/{id}/attachments` | owner, worker | list / add (`{filename, data_base64}`; PDF, JPEG or PNG, at most 3 MB) |
| `GET/POST /purchases/{id}/attachments` | owner | bill scans |
| `GET /attachments/{id}/download` | whoever may see the record | the bytes, as a download |
| `POST /attachments/{id}/void` | owner | remove with a reason |
| `GET/POST /recurring-expenses`, `PATCH /recurring-expenses/{id}`, `POST /recurring-expenses/generate {month}` | owner | templates and the button |

`GET /dashboard` gained `orders_in_work` and `low_stock` for everyone, and for the owner `orders_by_status`, `finance_month` and `needs_review`.

## Safety net and removing mistakes

| Route | Who | Purpose |
|---|---|---|
| `GET /system/health` | owner | `{ok, problems:[{level warn\|danger, code, message}], backup{count, newest, newest_age_hours}, second_copy, disk{free_mb}, database{size_bytes}, automatic_backup{enabled, last_at, last_error}}` |
| `POST /estimates/{id}/delete` `{reason}` | owner, worker | remove an estimate made by mistake (409 while a live order was made from it) |
| `POST /customers/{id}/delete` `{reason}` | owner | remove a customer nothing refers to (409 names what does) |
| `POST /salary-periods/{id}/delete` `{reason}` | owner | remove a salary month with nothing recorded in it |
| `POST /expenses/{id}/restore` | owner | undo a void |

`GET /dashboard` (owner) also carries `system_health {ok, problems}`.
