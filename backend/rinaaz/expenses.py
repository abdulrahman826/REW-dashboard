"""Ordinary expenses (spec C.7, D.6). Any authorized workshop user may create and edit entries (CR-1); every edit keeps the
before/after values in `expense_revisions`; voiding is owner-only with a reason; there is no delete.

Salary and bonus are NOT expenses: the two payroll categories are reserved headings fed by the salary ledger, and a
trigger refuses an expense that uses one (S1). An expense carries no worker reference (S2). A payment against an expense is
a cash event only; the expense is recognised on its own date."""
import re
from datetime import date, datetime, timezone

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from rinaaz import ledger as lg
from rinaaz import services as svc
from rinaaz.models import Expense, ExpenseCategory, ExpensePayment, ExpenseRevision, Job, Supplier, User

EXPENSE_FIELDS = ["expense_date", "category_id", "description", "amount_paise", "vendor", "supplier_id", "due_date", "job_id"]
PAYMENT_FIELDS = ["expense_id", "paid_on", "amount_paise", "mode_id", "reference"]
LIVE = Expense.voided_at.is_(None)
LIVE_PAY = ExpensePayment.voided_at.is_(None)
PAYROLL_WORDS = re.compile(r"\b(salary|salaries|wage|wages|bonus|incentive|advance)\b", re.I)
EDITABLE = {"expense_date", "category_id", "description", "amount_rupees", "vendor", "supplier_id", "due_date", "job_id"}
REQUIRED = {"expense_date", "category_id", "description", "amount_rupees"}


# ---------------------------------------------------------------- categories
def list_categories(s: Session, *, owner: bool) -> list[tuple[ExpenseCategory, int]]:
    """(category, entries using it). A worker gets the active ordinary categories only - the payroll headings are not
    something to choose."""
    q = select(ExpenseCategory).order_by(ExpenseCategory.sort, ExpenseCategory.id)
    if not owner:
        q = q.where(ExpenseCategory.kind == "ordinary", ExpenseCategory.active.is_(True))
    rows = list(s.scalars(q))
    used = dict(s.execute(select(Expense.category_id, func.count()).where(LIVE).group_by(Expense.category_id)).all())
    return [(c, used.get(c.id, 0)) for c in rows]


def add_category(s: Session, user: User, name: str) -> ExpenseCategory:
    name = " ".join((name or "").split())
    if not name or len(name) > 60:
        raise ValueError("enter a category name of up to 60 characters")
    lg._write_lock(s)
    if s.scalar(select(ExpenseCategory.id).where(func.lower(ExpenseCategory.name) == name.lower())) is not None:
        raise svc.Conflict(f"a category named '{name}' already exists")
    nxt = (s.scalar(select(func.max(ExpenseCategory.sort))) or 0) + 1
    cat = ExpenseCategory(name=name, kind="ordinary", active=True, sort=nxt, is_system=False)
    s.add(cat)
    s.flush()
    svc.audit(s, user, "expense_category", cat.id, "create", after=svc.snapshot(cat, ["name", "kind", "active"]))
    return cat


def update_category(s: Session, user: User, category_id: int, *, name: str | None = None,
                    active: bool | None = None) -> ExpenseCategory:
    cat = lg.get_or_404(s, ExpenseCategory, category_id, "category")
    if cat.kind == "payroll":
        raise ValueError("this heading is reserved for the salary ledger and cannot be changed")
    before = svc.snapshot(cat, ["name", "kind", "active"])
    if name is not None:
        name = " ".join(name.split())
        if not name or len(name) > 60:
            raise ValueError("enter a category name of up to 60 characters")
        lg._write_lock(s)
        clash = s.scalar(select(ExpenseCategory.id).where(func.lower(ExpenseCategory.name) == name.lower(),
                                                          ExpenseCategory.id != cat.id))
        if clash is not None:
            raise svc.Conflict(f"a category named '{name}' already exists")
        cat.name = name
    if active is not None:
        cat.active = active
    s.flush()
    after = svc.snapshot(cat, ["name", "kind", "active"])
    if after != before:
        svc.audit(s, user, "expense_category", cat.id, "update", before=before, after=after)
    return cat


# ---------------------------------------------------------------- entries
def _validated(s: Session, v: dict) -> dict:
    """Checks and converts the entry fields present in `v` (rupees -> paise); returns the column values."""
    out = {}
    if "expense_date" in v:
        if v["expense_date"] is None:
            raise ValueError("enter the expense date")
        out["expense_date"] = lg.check_date(v["expense_date"], "expense date")
    if "category_id" in v:
        cat = s.get(ExpenseCategory, v["category_id"]) if v["category_id"] is not None else None
        if cat is None:
            raise ValueError("choose a category")
        if cat.kind != "ordinary":
            raise ValueError("salary and bonus are recorded under Workers > Salary, not as expenses")
        if not cat.active:
            raise ValueError("this category is switched off")
        out["category_id"] = cat.id
    if "description" in v:
        text = " ".join((v["description"] or "").split())
        if not text:
            raise ValueError("enter a description")
        if len(text) > 200:
            raise ValueError("the description is longer than 200 characters")
        out["description"] = text
    if "amount_rupees" in v:
        out["amount_paise"] = lg.paise(v["amount_rupees"])
    if "vendor" in v:
        out["vendor"] = lg.clean(v["vendor"], 120)
    if "supplier_id" in v:
        if v["supplier_id"] is not None and s.get(Supplier, v["supplier_id"]) is None:
            raise ValueError("unknown supplier")
        out["supplier_id"] = v["supplier_id"]
    if "due_date" in v:
        out["due_date"] = lg.check_date(v["due_date"], "due date")
    if "job_id" in v:
        job = s.get(Job, v["job_id"]) if v["job_id"] is not None else None
        if v["job_id"] is not None and (job is None or job.deleted_at is not None):
            raise ValueError("unknown order")
        out["job_id"] = v["job_id"]
    return out


def warnings_for(description: str | None) -> list[str]:
    """S7: a warning (never a block) when the words look like payroll."""
    if description and PAYROLL_WORDS.search(description):
        return ["This looks like a salary, wage, bonus or advance. Record those under Workers > Salary so they are not counted twice."]
    return []


def _revision(s: Session, user: User, exp: Expense, no: int, before: dict | None, after: dict, reason: str | None) -> None:
    s.add(ExpenseRevision(expense_id=exp.id, revision_no=no, before=before, after=after, edited_by=user.id,
                          edited_at=datetime.now(timezone.utc), reason=lg.clean(reason)))


def create_expense(s: Session, user: User, *, paid: dict | None = None, **values) -> Expense:
    """`values`: expense_date, category_id, description, amount_rupees (required); vendor, supplier_id, due_date, job_id.
    `paid` ({mode_id, reference, paid_on}) records the full amount as paid at entry."""
    missing = [k for k in REQUIRED if values.get(k) is None]
    if missing:
        raise ValueError("fill in " + ", ".join(sorted(m.replace("_rupees", "").replace("_id", "").replace("_", " ") for m in missing)))
    cols = _validated(s, {k: v for k, v in values.items() if k in EDITABLE})
    if paid is not None:
        lg.check_mode(s, paid.get("mode_id"))
    lg._write_lock(s)
    exp = Expense(**cols, version=1, created_by=user.id)
    s.add(exp)
    s.flush()
    after = svc.snapshot(exp, EXPENSE_FIELDS)
    _revision(s, user, exp, 0, None, after, None)
    svc.audit(s, user, "expense", exp.id, "create", after=after)
    if paid is not None:
        _pay(s, user, exp, paid_on=paid.get("paid_on") or exp.expense_date, amount_paise=exp.amount_paise,
             mode_id=paid.get("mode_id"), reference=paid.get("reference"))
    return exp


def update_expense(s: Session, user: User, expense_id: int, values: dict, reason: str | None = None) -> Expense:
    """Only the keys present in `values` change. A real change stores a revision and bumps the version."""
    bad = set(values) - EDITABLE
    if bad:
        raise ValueError("cannot change: " + ", ".join(sorted(bad)))
    for k in REQUIRED & set(values):
        if values[k] is None:
            raise ValueError(f"{k.replace('_rupees', '').replace('_id', '').replace('_', ' ')} cannot be empty")
    lg._write_lock(s)
    exp = lg.get_or_404(s, Expense, expense_id, "expense")
    if exp.voided_at is not None:
        raise ValueError("a voided expense cannot be edited")
    cols = _validated(s, values)
    before = svc.snapshot(exp, EXPENSE_FIELDS)
    if "amount_paise" in cols and cols["amount_paise"] < lg.live_sum(s, ExpensePayment.amount_paise,
                                                                     ExpensePayment.expense_id == exp.id, LIVE_PAY):
        raise ValueError("the amount is less than what has already been paid: void a payment first")
    for k, v in cols.items():
        setattr(exp, k, v)
    s.flush()
    after = svc.snapshot(exp, EXPENSE_FIELDS)
    if after == before:
        return exp
    exp.version += 1
    exp.updated_by, exp.updated_at = user.id, datetime.now(timezone.utc)
    s.flush()
    _revision(s, user, exp, exp.version - 1, before, after, reason)
    svc.audit(s, user, "expense", exp.id, "update", before=before, after=after)
    return exp


def void_expense(s: Session, user: User, expense_id: int, reason: str) -> Expense:
    lg._write_lock(s)
    exp = lg.get_or_404(s, Expense, expense_id, "expense")
    if exp.voided_at is None and _paid(s, [exp.id]).get(exp.id, 0):
        raise ValueError("this expense has payments: void its payment first")
    lg.void_row(s, user, "expense", exp, reason, EXPENSE_FIELDS)
    return exp


# ---------------------------------------------------------------- payments against an expense (cash events only)
def _paid(s: Session, expense_ids) -> dict[int, int]:
    return lg.sums_by(s, ExpensePayment.expense_id, ExpensePayment.amount_paise, ExpensePayment.voided_at, expense_ids)


def _pay(s: Session, user: User, exp: Expense, *, paid_on, amount_paise: int, mode_id, reference) -> ExpensePayment:
    pay = ExpensePayment(expense_id=exp.id, paid_on=lg.check_date(paid_on, "payment date"), amount_paise=amount_paise,
                         mode_id=mode_id, reference=lg.clean(reference, 80), created_by=user.id)
    s.add(pay)
    s.flush()
    svc.audit(s, user, "expense_payment", pay.id, "create", after=svc.snapshot(pay, PAYMENT_FIELDS))
    return pay


def add_payment(s: Session, user: User, expense_id: int, *, paid_on: date, amount_rupees, mode_id: int | None = None,
                reference=None) -> ExpensePayment:
    amount = lg.paise(amount_rupees)
    lg.check_mode(s, mode_id)
    lg._write_lock(s)
    exp = lg.get_or_404(s, Expense, expense_id, "expense")
    if exp.voided_at is not None:
        raise ValueError("this expense is voided")
    owing = exp.amount_paise - _paid(s, [exp.id]).get(exp.id, 0)
    if amount > owing:
        raise ValueError(f"only {owing / 100:,.2f} is still unpaid on this expense")
    return _pay(s, user, exp, paid_on=paid_on, amount_paise=amount, mode_id=mode_id, reference=reference)


def void_payment(s: Session, user: User, payment_id: int, reason: str) -> ExpensePayment:
    lg._write_lock(s)
    pay = lg.get_or_404(s, ExpensePayment, payment_id, "expense payment")
    lg.void_row(s, user, "expense_payment", pay, reason, PAYMENT_FIELDS)
    return pay


# ---------------------------------------------------------------- reading
def status_of(exp: Expense, paid: int, today: date) -> str:
    if exp.voided_at is not None:
        return "void"
    if paid >= exp.amount_paise:
        return "paid"
    if exp.due_date is not None and exp.due_date < today:
        return "overdue"
    return "part" if paid else "unpaid"


def list_expenses(s: Session, *, start: date | None = None, end: date | None = None, category_id: int | None = None,
                  unpaid: bool = False, due_before: date | None = None, q: str = "", job_id: int | None = None,
                  include_voided: bool = False, limit: int = 50, offset: int = 0, totals: bool = False,
                  today: date | None = None) -> dict:
    """Newest first. `totals` (owner only) adds sums over every matching row, not just the page."""
    today = today or date.today()
    where = []
    if start is not None:
        where.append(Expense.expense_date >= start)
    if end is not None:
        where.append(Expense.expense_date < end)
    if category_id is not None:
        where.append(Expense.category_id == category_id)
    if job_id is not None:
        where.append(Expense.job_id == job_id)
    if q.strip():
        key = q.strip().lower()
        where.append(func.lower(Expense.description).contains(key, autoescape=True)
                     | func.lower(func.coalesce(Expense.vendor, "")).contains(key, autoescape=True))
    if not include_voided:
        where.append(LIVE)
    if unpaid or due_before is not None:
        paid_of = (select(func.coalesce(func.sum(ExpensePayment.amount_paise), 0))
                   .where(ExpensePayment.expense_id == Expense.id, LIVE_PAY).correlate(Expense).scalar_subquery())
        where.append(Expense.amount_paise > paid_of)
        if due_before is not None:
            where.append(Expense.due_date.is_not(None) & (Expense.due_date <= due_before))
    total = s.scalar(select(func.count()).select_from(Expense).where(*where))
    rows = list(s.scalars(select(Expense).where(*where).order_by(Expense.expense_date.desc(), Expense.id.desc())
                          .limit(limit).offset(offset)))
    paid = _paid(s, [r.id for r in rows])
    out = {"rows": rows, "paid": paid, "total": total, "today": today}
    if totals:
        live_where = [*where] if not include_voided else [*where, LIVE]
        amount = s.scalar(select(func.coalesce(func.sum(Expense.amount_paise), 0)).where(*live_where)) or 0
        paid_all = s.scalar(select(func.coalesce(func.sum(ExpensePayment.amount_paise), 0)).join(
            Expense, Expense.id == ExpensePayment.expense_id).where(*live_where, LIVE_PAY)) or 0
        out["totals"] = {"amount_paise": amount, "paid_paise": paid_all, "unpaid_paise": amount - paid_all}
    return out


def detail(s: Session, expense_id: int, *, owner: bool) -> dict:
    exp = lg.get_or_404(s, Expense, expense_id, "expense")
    pays = list(s.scalars(select(ExpensePayment).where(ExpensePayment.expense_id == exp.id).order_by(ExpensePayment.id)))
    out = {"expense": exp, "payments": pays,
           "paid": sum(p.amount_paise for p in pays if p.voided_at is None)}
    if owner:
        out["revisions"] = list(s.scalars(select(ExpenseRevision).where(ExpenseRevision.expense_id == exp.id)
                                          .order_by(ExpenseRevision.revision_no)))
    return out


def payroll_lookalikes(s: Session, limit: int = 200) -> list[Expense]:
    """S7 owner report: live entries whose description looks like payroll (the check is in Python: SQLite has no word regex)."""
    rows = s.scalars(select(Expense).where(LIVE).order_by(Expense.expense_date.desc(), Expense.id.desc()))
    return [e for e in rows if PAYROLL_WORDS.search(e.description or "")][:limit]


def restore_expense(s: Session, user: User, expense_id: int, reason: str | None = None) -> Expense:
    """Undoes a void: the entry counts again, exactly as it was. Payments that were voided with it stay voided."""
    lg._write_lock(s)
    exp = lg.get_or_404(s, Expense, expense_id, "expense")
    if exp.voided_at is None:
        raise ValueError("this expense is not voided")
    before = svc.snapshot(exp, [*EXPENSE_FIELDS, "voided_at", "void_reason"])
    exp.voided_at = exp.void_reason = exp.voided_by = None
    s.flush()
    svc.audit(s, user, "expense", exp.id, "restore", before=before,
              after={**svc.snapshot(exp, [*EXPENSE_FIELDS, "voided_at", "void_reason"]), "reason": lg.clean(reason)})
    return exp
