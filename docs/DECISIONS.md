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
| D-17 | **Schema changes** | A `meta.schema_version` row (now **3**); the app refuses to start on any other version. No migration framework: the one supported upgrade is the additive **2 -> 3** step in `init_db` (creates the `idempotency_keys` table, sets the version; nothing else is touched). `update.ps1` takes a backup first, and a schema-2 backup cannot be restored by a schema-3 program (restore refuses a mismatch). Every other version is refused. Money-creating POSTs (`/payments`, `/jobs`, `/jobs/extra`, `/scrap-sales`) honour an `Idempotency-Key` header so a retry after a lost reply cannot create a duplicate (keys expire after 24 h; see docs/API.md). | D |
| D-18 | **Display conventions** | Rupee symbol, Indian digit grouping (en-IN), kg to 3 decimals, dates `DD-MMM-YYYY`. Dates are the PC's local date. | D |

## Still provisional (owner to confirm)
| ID | Question |
|---|---|
| P-1 | Rounding mode of bills (half-up assumed) and whether cost figures should also be rounded. |
| P-2 | Profit uses the **billed (rounded) amount**; Excel used the unrounded product. They differ by less than Rs 0.50 per order. |
| P-3 | Whether the owner wants scrap sales tracked at all (D-1 requires it for scrap to count as profit). |
| P-4 | The default business header (name, address, phone) for printouts - left blank until the owner enters it in Settings. |

## Conflicts between the approved dashboard spec (audit/07) and these plans, and how they are resolved
- **Spec P1 tiles "Total Profit" and "Total Scrap"** conflict with the rule that unsold scrap is not revenue -> replaced by D-1 tiles.
- **Spec P3 form "Sheet cost / Scrap rate typed by user"** conflicts with D-6 for the assistant -> the owner types/prefills; the assistant does not.
- **Spec P8 "rate-by-thickness table"** is not built: O-3 says rates are manual.
- **Spec P9 "Restore"** is offline-only (D-14).
- **Spec 07 section 5 exclusions** (inventory, purchases, GST invoices, SMS) remain excluded.
