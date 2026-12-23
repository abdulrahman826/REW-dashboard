# RINAAZ user guide

Short, numbered task guides. **[O]** = owner only. Everything else can be done by the owner and the assistant. The assistant never sees profit, margin, sheet cost, scrap rate or scrap value, and has no Reports, Scrap sales, Settings, Backups or Audit log pages; the menu on the left shows only what your role may use.

Start: open the address your supervisor gave you (on the shop PC: `http://127.0.0.1:8000/`), log in with your user name and password. You are signed out automatically 12 hours after logging in; just log in again. Five wrong passwords in 10 minutes lock that user for 10 minutes. Change your own password under **Account**.

## 1. Create an order and its bill

1. Menu **Orders** > **New order**.
2. Choose or type the **customer**. Typing a new name creates the customer. Use the existing one if it is listed, to avoid duplicates.
3. Enter the **order date**, **height and width (inches)**, **thickness (mm)**, **pieces**, the **measured weight (kg)** of the cut pieces (from the scale, not the estimate), and the **price per kg**.
4. The calculation panel updates as you type: sheet weight, waste and the **amount, rounded to whole rupees**. [O] also sees sheet cost and margin; [O] fields "Sheet cost per kg", "Scrap price per kg" and density are prefilled from your previous order ("prefilled from order #N - confirm") and can be changed. The assistant does not enter these; the order uses the owner's default rates and is marked "rates to review" for the owner.
5. Optionally choose the **payment mode** and tick that it is already paid, and add notes.
6. **Create order**. You land on the order page. For work without a cut calculation, tick **Extra cutting (amount only, no size or weight)** at the top of the form and enter just an amount; it needs no rates.
7. To change an order later: open it > **Edit**. Print a slip with **Print order slip**.

If the owner has not set default rates, the assistant cannot create orders and gets a message asking the owner to enter them (Settings > Rates & density).

## 2. Record a payment

1. Open the order > **Record payment** (or **Payments & Dues** > **Record payment** next to the customer).
2. Enter the **amount received (whole rupees)**, date, mode and an optional note. **Save payment**.
3. The order shows Paid and Due; the status becomes PAID when nothing is left.

## 3. Partial payment, several orders, credit

- **Partial**: enter less than the due amount; the rest stays due on that order.
- **Payment for a customer without choosing an order** (from Payments & Dues): it settles that customer's oldest unpaid orders first.
- **More than owed**: a payment aimed at one order is capped at what that order owes; the excess is kept as **customer credit** (same date and mode). Credit is **never applied automatically**.
- To use credit: Customers > the customer > **Apply credit**; it settles the oldest open orders.
- Outstanding and credit are shown separately and are never netted against each other.

## 4. Estimate and quotation

1. Menu **Estimates** > **New estimate**. Enter pieces, **height and width (inches)**, thickness, your selling price per kg (in the black box: it shows dots, not the number) and the **waste** (default 30 %; change it for the design). The waste is a percentage of the **total sheet weight of all the pieces together**, not of one piece: with 2 pieces, 30 % means 30 % of the weight of both. (It is the same percentage for each piece, so there is nothing to multiply.)
2. The results show the **number of sheets**, the **weight per sheet**, the **total weight** (all the sheets together), the **final weight** (total weight minus waste), the **waste weight** and the sell value (final weight times the price per kg). (The assistant needs the owner's default rates to be set; [O] additionally sees material cost and margin.) The cost rates are not shown on this page: [O] they are taken from your newest order with typed-in rates, or else from the Settings defaults.
3. **Save estimate** (customer optional). Open it and **Print quotation**: a page headed with the business details from Settings, customer, size, thickness, pieces, estimated weight and the rounded total, marked "Estimate - not an invoice". It does not show the price per kg, cost, margin or scrap.
4. When the customer agrees: open the estimate and press **Create order**. The inputs are copied and linked to the estimate; the estimated weight is only a hint: **you must enter the measured weight**.

## 5. Find who owes money (dues)

1. Menu **Payments & Dues**, **Dues** tab: customers with an unpaid balance, how much, the oldest due date and open orders. The totals at the top show total outstanding and total credit held.
2. Click a customer for their orders, payments and a statement (**Print statement**; [O] **Export Excel statement**). Phone numbers are shown to help you call them.
3. The Dashboard also lists the top dues.

## 6. Daily report [O]

1. Menu **Reports**, choose **Day** and a date (or Week, Month, or a From/To range and "Group by").
2. Read the summary tiles and, for a day, the lists of that day's orders, payments and scrap sales. **Print** gives a printable report. Section 11 explains each figure.
3. The Dashboard shows today and this month at a glance.

## 7. Export to Excel [O]

On **Orders**, **Payments & Dues**, **Reports** and a customer's page use the **Export Excel** button. The file (.xlsx, built by the server from the current filters) is downloaded by the browser; open it in Excel. Totals are formulas: if a viewer shows blanks, open it in Excel itself. The assistant has no export buttons.

## 8. Print

Use **Print**, **Print order slip**, **Print quotation** or **Print statement**. The browser print window opens: choose the printer, or **Save as PDF**; untick "Headers and footers" for a clean page. Menus and buttons are not printed. Owner-only figures do not appear on customer-facing prints.

## 9. Record a scrap sale [O]

1. Menu **Scrap sales** > **Record a scrap sale**: date, **weight sold (kg)**, **amount received (whole rupees)**, optional buyer and note. **Record sale**.
2. Only recorded sales count as scrap income. The page shows scrap on hand and the estimated value of unsold scrap, which is **not** counted as profit.
3. Wrong entry: **Void** it with a reason (it stays visible when "include voided" is on, and is excluded from every total).

## 10. Correct mistakes: void, delete, merge [O]

- **Void a payment** [O]: Payments & Dues > History > **Void**, reason required. It is struck through and excluded from all totals.
- **Delete an order** [O]: open it > **Delete**, reason required. Its payments are not lost: they are kept as customer credit, so cash totals do not change. The screen says so before you confirm.
- **Merge duplicate customers** [O]: customer page > **Merge**, choose the customer to keep. Orders, payments, estimates, refunds and kept credit move to it; the duplicate is hidden (not shown, kept for the record). There is no un-merge screen.
- Edits to an order are allowed to both roles; every change is recorded in the audit log [O].
- Wrong amount or name on a payment: the owner voids it and records it again.

## 11. Backups [O]

- Menu **Backups**: list of backups with their size, age and a verified mark. **Back up now** makes one immediately. A nightly backup is made automatically at 22:00 if it was set up (ask your supervisor to check the newest is less than a day old).
- Restoring is not done from this page (the shop must be stopped for it): the page shows the steps, and `docs/OPERATIONS.md` section 7 has them in full. Never restore without writing down the file name first.

## 12. What the report figures mean

| Figure | Meaning |
|---|---|
| **Billed** | Total of the orders dated in the period (live, not deleted), whether or not they were paid. |
| **Collected** | Payments recorded (not voided) with a payment date in the period. An unpaid bill adds nothing. A payment today for an old bill counts today. |
| **Outstanding now** | What customers still owe today, over all orders, per customer never below zero. Not limited to the period. |
| **Customer credit now** | Money paid that is not on any order. Separate; never subtracted from outstanding. |
| **Margin on billed orders** | Billed amount minus sheet cost of those orders. Scrap is not included. |
| **Scrap sold (realized)** | Scrap sales you recorded with a sale date in the period. |
| **Estimated unsold scrap** | waste x scrap price per order, an estimate shown for information. Never added to profit. An order whose measured weight exceeds its sheet weight adds nothing. |
| **Profit** | Margin on billed orders + scrap sold in the period. |
| **Profit including unsold scrap** (order page, [O]; the old workbook's profit) | Margin + estimated scrap, kept to compare with the old workbook; it is not used in any total. |

Billed vs collected vs outstanding: a Rs 10,000 order today, with Rs 4,000 paid today, shows billed 10,000, collected 4,000; outstanding rises by 6,000. Profit uses the billed amount, so it is "earned" when the order is billed, not when the cash arrives.

## 13. Rules that are provisional

These follow `docs/DECISIONS.md` and may change when the owner confirms them:

- **Rounding (awaiting your confirmation, P-1)**: a bill is rounded once to whole rupees, **half up** (Rs 1,450.50 becomes 1,451; Rs 1,450.49 stays 1,450). The same rounded amount appears on the order, payments, dues, reports, exports and printouts. Payments are whole rupees. This is applied for now but is not final until you confirm it.
- **Profit comes from the billed (rounded) amount**; the old Excel used the unrounded product, which differs by less than Rs 0.50 per order (D-20; confirm together with P-1). For example a Rs 1,377.50 bill is billed as Rs 1,378, so its margin is Rs 0.50 higher than an unrounded calculation.
- **Scrap** counts as income only when you record an actual sale (date, kg, rupees) under Scrap sales (D-21). Scrap not yet sold is shown separately as an estimate and never as profit.
- **Business header** on quotations, statements and order slips comes only from Settings > Business (D-22); nothing is filled in for you, and fields you leave empty are simply not printed.
- Density 8.2, waste 30 %, sheet cost and scrap price are the owner's inputs; the measured weight, not the estimate, is what the bill uses.

## 14. Orders that are not finished yet: confirm, advance, complete, cancel

Use this when the customer agrees to an estimate but the work is not done. (Section 1 is still the way to record a finished, weighed order.)

1. Open the estimate > **Confirm order**. Optionally enter an **advance** (whole rupees, date, mode, reference such as the UPI or cheque number). The order is created as **Pending**. Nothing is billed, nothing is owed and it does not appear in dues or in the order totals yet; the advance is held on the order.
2. When work starts: open the order > **Start work** (In progress).
3. When the pieces are finished and weighed: **Complete and bill**. Enter the **actual finished weight**; the bill is that weight times the price per kg, rounded to whole rupees. The advance stays on the order, so only the rest is due. If the advance is more than the bill, the extra becomes customer credit. A discount or an extra charge is **not** part of this step: it is the owner's last step, after the bill is calculated (see below).
4. Record the remaining payment as usual (section 2); the order becomes PAID.
5. If the customer withdraws: [O] opens the order > **Cancel order** with a reason. The advance is **not lost and not income**: it becomes customer credit.
6. [O] Customer page, when there is credit: **Refund credit** records money actually paid back (cash out). **Keep credit as income** is the owner's own decision, needs a reason, and is the only way credit becomes income. Both can be voided with a reason.
7. Orders recorded before this feature show **Recorded before tracking**: nobody knows if or when the work finished. [O] can mark one **Completed** (nothing about its bill changes).

**Discount or extra charge on the final bill [O].** On a completed order, under the calculation (after Amount, Paid and Due), press **Give a discount or add an extra charge**. Choose Discount or Extra charge, type the amount in whole rupees and the reason (required), and check the **Final bill** shown. The order page then shows the bill from weight and price, the discount or charge with its reason, and the final bill; dues, payments, reports and prints use the final bill. Money already paid above a lowered final bill becomes customer credit. **Change the discount or extra charge** replaces it; **Remove the change** puts the calculated bill back. Profit moves by the same amount. Every change is in the order's Progress list and the audit log.

The order page's **Progress** list shows who did each step and when. Payments show a **Reference** and a **Type** (Advance, Payment, Final payment, Credit).

## 15. Expenses, suppliers, workers and salaries, owner drawings

**Expenses (everyone).** Open **Expenses** and press **Add expense**: date, category, description, amount (paise allowed, for example 185.50), optional vendor and due date. Tick *Paid now* if the whole amount was paid. If a bill is paid later, open the entry and use **Add payment**. Anyone may correct an entry with **Edit**; every change keeps who changed it, when, and the old and new values. A worker sees the entries only: no totals and no categories screen. The owner also sees the totals for the filters, the history of each entry, and can **Void** an entry (reason required; it stays in the list struck through). An entry with a payment is voided in two steps: open it, void the payment, then void the entry. Salary, wages, bonus and advances to workers do **not** belong here: use Workers, so they are never counted twice. If you type such a word the screen warns you, and the owner has a list of such entries to check.

**Suppliers (owner).** Add the supplier, then **Add bill** (invoice number, date, total, optional due date). A bill is money we owe; it is not an expense and adds no stock yet. **Pay** records a payment against a bill (never more than is still owed). **Give advance** records money paid before a bill; **Apply to a bill** uses it against a bill of the same supplier without any new cash. The supplier page shows what we owe, what is overdue, the advance held and the net position. A bill with payments cannot be voided until the payments are voided.

**Workers and salary (owner).** Add each worker with the monthly salary. When a worker leaves the shop, open them and press **Worker left the shop**, choose the last working day: they disappear from the list of workers (tick *Show workers who left* to see them), no salary is made for later months, and their salary, advances and payments stay in the records so the accounts remain correct. **Worker is back** undoes it. Under **Salary by month** press *Generate this month's salaries* (safe to repeat). Open a worker's month to add a **bonus, incentive or deduction** (a reason is required), **take back an advance**, **pay salary** and finally **Close month**. The salary cost is the only salary expense: base + bonuses - deductions. Taking back an advance lowers what is paid, not the cost. A raise ("Change salary") applies from the next month generated. A closed month cannot be changed.

**Owner drawings (owner).** Record what you take out of the business. It is not an expense and does not reduce the shop's operating profit; it is shown below it.

Nothing in this section changes any order, bill, customer balance or existing report figure.

## 16. Stock: inventory, supplier bill sheets, counts, opening stock

**Who sees what.** Everyone sees **Inventory**: the sheets and offcuts and how many are on hand, with a LOW flag when an item is at or below its low-stock level. Only the owner sees value, average cost, the movements, the opening stock and materials.

**Starting.** The owner adds each kind of sheet (material, thickness, length and width in inches; **Add item**). Then either record the **opening stock** (what is on the shelves today: *Start opening stock*, fill the lines, *Finalize*; a cost per sheet is optional and a line without one is kept as "cost not set"), or enter a supplier bill and use **Add sheets** on that bill (Suppliers > the supplier): the lines must add up to the bill total, any freight is shared over the sheets, and the sheets go into stock at their full cost. Finalizing the opening stock cannot be undone: later corrections are **Adjust** (found, removed, damaged, each with a reason) or **Record a count** (what you counted against the book; any difference needs a reason).

**Cost.** Stock is valued at the average cost of the sheets of that item. A purchase is never an expense: it is stock until the material is used.

## 17. Material for an order

On a pending or in-progress order, the **Material** card shows the sheets issued. **Issue material** takes sheets from stock at once. **If you issue more than the recorded stock you are never stopped**: the recorded part is issued, the rest is noted as a shortage, and the owner is asked to review it. **Record damage** charges a damaged sheet to the order. When the work is done, **Close out material**: enter the finished weight and each leftover, an offcut worth keeping (size, and its weight if it is an irregular shape) or scrap. A leftover offcut goes back into stock; its value is the share of the cost of the sheets used that its weight represents, so the order is charged only for what was really used. After this, only the owner can change what a leftover is.

**Needs review (owner).** Inventory > *Needs review* lists shortages (resolve each: give the cost per sheet and how you arrived at it, or say the stock existed, or that no cost applies, or that it did not happen) and offcuts with no weight (enter the weight). An odd-shaped offcut cannot be used or removed until the owner has weighed it, and all the offcuts of an order together cannot weigh more than its sheets. Until these are resolved the order's cost is shown PROVISIONAL; once it is final it is never restated.

## 18. Finance (owner)

**Finance** shows, for a month, the **operating profit statement** (revenue, material cost, direct costs, gross profit, scrap sold, expenses including the salaries from the salary ledger, operating profit, and your drawings below it), the **cash flow** (what came in and went out, and a bridge from operating profit to cash that must say RECONCILED), and the **balances** (what customers owe and hold, what we owe suppliers and staff, stock value and material in unfinished orders). It is a management view, not audited accounts. A figure is marked **Provisional** while it rests on an order with an open shortage, an unweighed offcut, no recorded material or stock with no cost set.

## 19. Receipts and monthly expenses

In an expense, **Receipts** lets anyone attach a PDF, JPEG or PNG (up to 3 MB); click the name to download it. Only the owner can remove one. On the Expenses page the owner can list **Recurring expenses** such as rent and press **Create this month's entries**: nothing is booked until you press it, and pressing it again does not duplicate anything. Receipts are inside the database, so every backup contains them.

## 20. The safety check, and what to do when you entered something wrong

**Safety check (owner).** The top of the **Backups** page tells you in plain words whether your data is safe: the newest backup and its age, whether a second copy on a USB drive or another disk is being made, free disk space, and whether the automatic backup worked. A coloured line also appears on the Dashboard when something needs attention. The program also makes a backup by itself after the day's changes (if the last one is more than 4 hours old). One page, in plain words, on what to do if something stops working: `docs/IF_SOMETHING_GOES_WRONG.md`.

**Entered something by mistake?** Open it. An **order**, **payment**, **expense**, supplier bill or payment, salary entry, drawing or scrap sale can be voided or deleted by the owner with a reason; it stays in the history and every total corrects itself. A worker can correct an expense or an order with **Edit**, or ask the owner. New: an **estimate** made by mistake can be deleted (owner or worker); a **customer** added by mistake can be deleted by the owner while it has no history (otherwise merge it); a **salary month** generated by mistake can be removed while it is empty; an **expense voided by mistake** can be restored (open it and press *Restore expense*).
