# Decisions register

Status: **O** = decided by the owner; **D** = conservative default chosen by the project (transparent, reversible, change here first); **P** = provisional, still to be confirmed by the owner.

## Owner decisions (from the audit)
| ID | Decision | Status |
|---|---|---|
| O-1 | Start fresh. No historical orders are imported or invented. | O |
| O-2 | Density defaults to **8.2** and is owner-configurable. | O |
| O-3 | Sheet cost/kg and scrap price/kg vary; they are entered per job, never taken from a rate table. | O |
| O-4 | Loss defaults to 30 % and is edited per estimate (depends on the design). | O |
| O-5 | Order weight is the **measured post-cut weight**. The estimator is only a forecast. | O |
| O-6 | Bills are rounded to **whole rupees**. | O (mode: P) |
| O-7 | The unexplained `+200*1.5` term of the old estimator is not carried over. | O |
| O-8 | Users: owner and assistant only. Owner-only financial data is protected at the API level. | O |

## Conservative defaults chosen for the previously open points
| ID | Topic | Default | Status |
|---|---|---|---|
| D-1 | **Scrap profit recognition** | Estimated scrap value (waste kg x scrap rate) is shown as an *unrealized estimate* and is **never** counted as profit or revenue. Scrap revenue is realized only when the owner records an actual **scrap sale** (date, kg, rupees). Reports show: billed, collected, outstanding, *margin on billed orders (excl. scrap)*, *scrap sold (realized)*, *estimated unsold scrap (not counted)* and **profit = margin on billed orders + scrap sold in the period**. The per-order `profit` field kept for Excel parity (margin + estimated scrap) is labelled "Excel-style profit incl. estimated scrap" and used nowhere in totals. | D |
| D-2 | **Unpaid bills** | A bill is *billed*, not *collected*. "Collected" is the sum of recorded, non-voided payments by payment date. "Outstanding" is the sum over live orders of what each still owes (floored at zero per order); customer credit is separate and never netted. | D |
| D-3 | **Credit / overpayment** | A payment aimed at one order is capped at what that order still owes; the excess is stored as **unallocated customer credit** (a separate payment row, same date and mode). Credit is **never applied automatically**. Anyone can press "Apply credit" on a customer, which moves credit to that customer's oldest open orders. Credit is visible on the customer and Dues pages. | D |
| D-4 | **Deleting an order that has payments** | Owner-only, reason required. Its payments are **detached and kept as customer credit** (audited per payment), so cash totals never change. The UI states this before confirming. | D |
| D-5 | **Voiding a payment** | Owner-only, reason required, soft (`voided_at`). Voided payments are excluded from every total and shown struck through in history. | D |
| D-6 | **Assistant and cost rates** | The assistant neither sees nor types sheet cost or scrap rate. Their orders and estimates use the owner's **default rates** (Settings). Such orders carry `rates_source = default` and a visible "rates to review" badge for the owner, who can enter the real rates later (which sets `rates_source = entered`). If the owner has not set default rates, the assistant gets a clear 422 asking for them. | D |
| D-7 | **Owner rate prefill** | When the owner creates an order or estimate, cost and scrap fields are prefilled with the values of the owner's previous order, shown with the label "prefilled from order #N - confirm". They are editable and stored per job. | D |
| D-8 | **Profit visibility** | Owner only. The assistant never receives profit, margin, sheet cost, scrap rate or scrap value in any response. | D |
| D-9 | **Estimator permissions** | Owner: all inputs. Assistant: pieces, sides, thickness, sell price/kg and loss share only; density and rates come from defaults; outputs limited to weights and customer-facing sell value. | D |
| D-10 | **Quotation** | A printable page with the business header from Settings, customer, size/thickness/pieces, estimated weight, price/kg and rounded total. No cost, margin, scrap or density. Marked "Estimate - not an invoice". | D |
| D-11 | **Estimate to order** | Copies the estimate inputs and links `estimate_id`. The forecast weight is shown as a labelled hint; the user must enter the **measured** weight (required). | D |
| D-12 | **Customer merge** | Owner-only. Moves orders, payments and estimates to the chosen customer; the source record is kept hidden with `merged_into_id` for traceability and audited. No un-merge screen in v1. | D |
| D-13 | **Sessions** | Absolute expiry 12 h (configurable), signed cookie, login throttling (5 failures per 10 min per username+IP). | D |
| D-14 | **Backups and restore** | Automated nightly backup via Windows Task Scheduler plus on-demand backup in the UI; integrity-checked, retention 30 daily + 12 monthly. **Restore is offline only** (stop the app, run the restore script): restoring a live SQLite file from a web request is unsafe, so the UI lists, creates and downloads backups and shows the restore steps, with no button that cannot work. | D |
| D-15 | **Network exposure** | App listens on `0.0.0.0` only when installed by the setup script; Windows Firewall rule limited to the Private profile and the local subnet. Never port-forwarded or published. | D |
| D-16 | **Exports and print** | Excel (`.xlsx`, built on the server) for orders, dues, payments, reports and customer statements; printing through the browser print dialog (print stylesheets), which also gives "Save as PDF". | D |
| D-17 | **Schema changes** | A `meta.schema_version` row (now **4**); the app refuses to start on any other version. Ordered, idempotent steps live in `rinaaz/migrations.py` (2 -> 3 creates `idempotency_keys`; 3 -> 4 creates `schema_migrations`, no data change). **Nothing migrates at startup and nothing is migrated in place**: `migrate --yes` and `restore` copy the verified backup to a staged database, migrate and validate it there (row counts and legacy totals identical), preserve the live database, then swap the file in and confirm it, with automatic roll-back (spec F.1a). `update.ps1` takes a backup first and runs `migrate --yes`; backups of schema 2 or 3 stay restorable, backups newer than the program and unknown versions are refused. Money-creating POSTs (`/payments`, `/jobs`, `/jobs/extra`, `/scrap-sales`) honour an `Idempotency-Key` header so a retry after a lost reply cannot create a duplicate (keys expire after 24 h; see docs/API.md). | D |
| D-18 | **Display conventions** | Rupee symbol, Indian digit grouping (en-IN), kg to 3 decimals, dates `DD-MMM-YYYY`. Dates are the PC's local date. | D |

## Finalized rules (2026-10-23 instruction; verified by tests in `backend/tests/test_rounding_consistency.py`)
| ID | Rule | Status |
|---|---|---|
| D-19 | **Bill rounding.** Each bill (`price/kg x measured kg`) is rounded **half-up to a whole rupee, once**, in `calc.round_rupees`. Ties go up (Rs 1,377.50 -> 1,378; 7.50 -> 8; 0.50 -> 1); values just below a tie go down. The rounded amount is the single figure used everywhere: order detail and lists, live calculation panel, payments and dues, customer balances, reports, dashboard, Excel exports and printouts. Payments are whole rupees only (fractions are rejected with 422). Cost, waste, scrap value and margin are **not** rounded in storage or API (the UI shows them with up to 2 decimals). | **Provisional - awaiting the owner's confirmation.** Applied meanwhile; NOT approved as permanent. |
| D-20 | **Profit basis.** Margin = rounded billed amount - sheet cost (unrounded). Order details (`margin`, `excel_profit`) and every report (`margin`, `profit`, series, exports) use the same rounded amount. Compared with an unrounded calculation, margin differs by the rounding difference of each bill (strictly less than Rs 0.50 per order; exactly +0.50 on a tie such as Rs 1,377.50 billed as 1,378). Over many orders the differences are random in sign and mostly cancel. | Follows D-19, so also provisional. |
| D-21 | **Scrap sales.** Scrap is tracked separately from orders. The owner records each actual sale (date, kg, rupees, optional buyer/note; schema table `scrap_sales`, rupees stored as whole-rupee paise, voidable with a reason, audited). **Scrap revenue enters profit only when a sale is recorded** (`profit = margin on billed orders + recorded, non-voided scrap sales in the period`). Unsold scrap stays a separate, clearly labelled estimate (`est_unsold_scrap_value`, `scrap_on_hand_kg`) and never counts as profit or revenue; a voided sale stops counting. Sale proceeds are not forced to equal the estimate. | Decided. |
| D-22 | **Printout header.** Business name, address, phone and quotation footer come only from **Settings > Business** (owner-only edit, audited) via `GET /reference`. Nothing is hardcoded: quotation, customer statement and order slip print the header only for the fields that are set, and show an on-screen notice (quotation/statement) when the name is empty. The browser tab / login title "RINAAZ Workshop" is the product name, not a business detail. | Decided. |
| D-23 | **Height and Width.** An estimate takes `height_in` and `width_in`; new estimates store them with `dim_v` 2, and the order draft maps them straight across (height to height, width to width). Before this change the estimator asked for "Side A" and "Side B" and the order draft turned A into the order WIDTH and B into the HEIGHT, so the names did not say what was meant. Weights and money are unchanged (the plate weight formula is symmetric). Estimates saved earlier keep their stored `side_a_in` / `side_b_in`, are never edited, convert with the mapping they always had and are labelled "Side A / Side B, entered before the Height/Width change - check the sizes before ordering". Every screen, print and export now shows **Height first** ("H 72 x W 48 in"; the Excel export column is "Size H x W (in)"). Open question for the owner (UD-2 in the specification): whether old estimates meant Side A as the width. | D |

## Still provisional (owner to confirm)
| ID | Question |
|---|---|
| P-1 | **Rounding mode of bills.** Half-up to whole rupees is applied (D-19) but is **not yet confirmed** by the business owner. Open: whether the owner wants half-up, always-down, or nearest-5; whether cost figures should also be rounded. Changing it is one function (`calc.round_rupees`) plus the tests that pin ties. |
| P-2 | Profit from the rounded billed amount (D-20); Excel used the unrounded product. Confirm with the owner together with P-1. |

## Conflicts between the approved dashboard spec (audit/07) and these plans, and how they are resolved
- **Spec P1 tiles "Total Profit" and "Total Scrap"** conflict with the rule that unsold scrap is not revenue -> replaced by D-1 tiles.
- **Spec P3 form "Sheet cost / Scrap rate typed by user"** conflicts with D-6 for the assistant -> the owner types/prefills; the assistant does not.
- **Spec P8 "rate-by-thickness table"** is not built: O-3 says rates are manual.
- **Spec P9 "Restore"** is offline-only (D-14).
- **Spec 07 section 5 exclusions** (inventory, purchases, GST invoices, SMS) remain excluded.
