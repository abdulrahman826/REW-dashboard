# Rinaaz Backend Implementation Plan (Plan 1 of 3)

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build the tested backend of the Rinaaz order/estimate/payment system that replaces `ddaily Sales_Report.xlsm` and `taz Rinaaz Weight Calculation.xlsx`: calculation engine, database, business services, reports, login with two roles, and a JSON API.

**Architecture:** One Python package `rinaaz` served by FastAPI over SQLite. All arithmetic lives in one pure module (`calc.py`) that is unit-tested against values taken from the Excel files. Services own business rules and write an audit row for every change. The API is thin and hides profit and cost from the assistant role. Plans 2 (React UI) and 3 (backup, LAN deployment, parallel run) consume this API.

**Tech Stack:** Python 3.12, FastAPI, SQLAlchemy 2, SQLite (WAL), pytest, httpx (test client). The pinned versions in Task 1 were installed together and the full suite (57 tests) passed on 2026-10-21 in a scratch environment before this plan was written. The code in this plan is that tested code, verbatim.

## Source of truth
Approved specs: `audit/07_DASHBOARD_PRODUCT_SPEC.md`, `audit/08_DATABASE_AND_ARCHITECTURE.md`, `audit/09_MIGRATION_AND_TEST_PLAN.md`; owner answers in `audit/10_OPEN_QUESTIONS.md` section 0. Formulas: `audit/02_FORMULA_CATALOG.md`. Golden values: `audit/data/recompute_checks.csv`.

## Global Constraints
- Density default **8.2**, editable by the owner only (owner decision 2026-10-21).
- Sheet cost per kg and scrap price per kg are **typed per order/estimate and stored on it**; there is no rate table.
- Loss share is an **input per estimate**, default 0.3.
- Bill **amount is rounded to whole rupees** (half-up assumed; mode still to be confirmed). Cost, waste, scrap value and profit are **not** rounded in storage or API.
- Money in the database is **integer paise**, always a multiple of 100 for job amounts. Decimals (inches, mm, kg, rates) are stored as text and handled as `decimal.Decimal`, never as float.
- Order status is **derived** from payments (`PAID`/`DUE`), never stored. Order numbers are never reused; deletes are soft and need a reason.
- Editing an order never changes its `order_date` unless that field is sent.
- Roles: `owner` and `assistant` only. Assistant responses contain no profit, margin, sheet cost, scrap rate or scrap value. Reports, deletes, and density/rate edits are owner-only.
- Start fresh: **no import code** and no import tables.
- Every write path records an `audit_log` row.
- Excel golden vectors: ledger row 15 (density 7.9, rates 70/33) and estimator Sheet1 (density 8.2, loss 0.3). A calculation may be called "matching Excel" only for these vectors until the owner supplies more.

## Pre-flight resolutions (controller decisions, 2026-10-21; they override the task text below where they differ)
Safe, reversible decisions taken before execution. Each is isolated so it can be changed later.

| # | Issue found when reviewing plan against the approved spec | Decision |
|---|---|---|
| R1 | **Rounding.** Owner: bills in whole rupees; rounding mode and whether profit is rounded were left open. | Keep: amount = round-half-up to whole rupees; cost, waste, scrap, profit unrounded. Isolated in `calc.round_rupees` / `calc.order_figures`. **Unresolved with owner.** |
| R2 | **Profit basis.** Excel profit used the *unrounded* `price x weight`; plan uses the *billed (rounded)* amount. | Keep the plan (profit reflects money actually billed). Differs from Excel by < Rs 0.50 when price x weight is not a whole rupee; identical for the golden vector. One-line change in `calc.order_figures` if reversed. **Unresolved with owner.** |
| R3 | **Scrap in profit.** Owner said scrap price "varies"; did not say whether unsold scrap counts as profit. | Keep Excel behaviour (scrap value is included in profit). **Unresolved with owner.** |
| R4 | **Credit / overpayment.** Spec says overpayment is shown as credit; it does not say credit auto-applies to later orders. | Keep plan: a customer's outstanding balance nets all payments (negative = credit); an individual order's PAID/DUE uses only payments linked to it. Credit is NOT auto-applied. Pinned by a characterization test in Task 8. **Unresolved with owner.** |
| R5 | **Assistant sees cost via the estimator.** Spec 07: the assistant "cannot see profit/cost", but the plan only masked order endpoints; estimate endpoints returned material cost, margin and scrap value. | Mask those fields for the assistant on `/calc/estimate`, `POST /estimates`, `GET /estimates/{id}` (Task 8). |
| R6 | **Assistant must type sheet cost and scrap rate to enter an order** (both are required inputs), so the assistant necessarily knows the rates they type. | Keep (restrictive, simplest). Not masked from their own input; never echoed back. **Unresolved with owner:** should the assistant instead be given hidden defaults? |
| R7 | **API docs publicly reachable.** FastAPI serves `/docs` and `/openapi.json` unauthenticated. | Disable them (Task 8). |
| R8 | **Repository is public.** | No workbook data, customer names, `audit/data`, databases or secrets are ever committed. `golden_vectors.json` contains numbers only. The `audit/` documents stay local. |
| R9 | **Repo layout.** Plan assumed a new repo `rinaaz/`. The real repo is `REW-dashboard` (cloned, branch `feat/backend-plan-1`). | `backend/` lives at the repo root of `REW-dashboard`. Ignore the `mkdir rinaaz` / `git init` lines of Task 1 Step 1. Python package name stays `rinaaz`. |
| R10 | **Virtualenv and database inside OneDrive.** The repo sits under OneDrive; syncing a venv or a live SQLite WAL database is slow and can corrupt data. | Venv lives at `C:\Users\<user>\.venvs\rew-dashboard` (outside the repo). The runtime database must be outside OneDrive (README uses `%LOCALAPPDATA%\rew-dashboard\rinaaz.db`). Tests use temp folders. |
| R11 | **Unreachable/unknown.** | Not implemented, not invented: `+200*1.5` from the old estimator; auto-applied credit; assistant visibility of profit beyond the rules above; login rate limiting (known limitation). |

## File Structure (repo root `REW-dashboard/`)
```
rinaaz/
  .gitignore
  backend/
    requirements.txt        pinned dependencies
    pytest.ini              test discovery, import path
    README.md
    rinaaz/
      __init__.py
      calc.py               pure calculations (no I/O)
      db.py                 engine, Decimal-as-text type, seed
      models.py             SQLAlchemy tables
      services.py           business rules + audit
      reports.py            totals, weekly, monthly
      security.py           scrypt password hashing
      api.py                FastAPI app factory + routes
      cli.py                create-user command
      main.py               uvicorn entry point
    tests/
      conftest.py  test_calc.py  test_db.py  test_services.py
      test_reports.py  test_security.py  test_api.py
```

---

### Task 1: Repository scaffold

**Files:**
- Create: `.gitignore` (repo root)
- Create: `backend/requirements.txt`
- Create: `backend/pytest.ini`
- Create: `backend/rinaaz/__init__.py` (empty)
- Create: `backend/tests/` (empty folder, filled by later tasks)

**Interfaces:**
- Produces: a virtualenv in which `pytest` runs from `backend/`, and an importable package `rinaaz`.

- [ ] **Step 1: Create the folders and the virtualenv (resolutions R9, R10)**

The repository is already cloned at `C:\Users\<user>\OneDrive\Desktop\REW-dashboard` on branch `feat/backend-plan-1`; do not run `git init`.
```bash
mkdir -p backend/rinaaz backend/tests && cd backend
# Virtualenv OUTSIDE the OneDrive folder:
python -m venv C:/Users/<user>/.venvs/rew-dashboard
# Git Bash: source /c/Users/<user>/.venvs/rew-dashboard/Scripts/activate
# PowerShell: C:\Users\<user>\.venvs\rew-dashboard\Scripts\Activate.ps1
```

- [ ] **Step 2: Write the config files and the empty package marker**

`.gitignore` (repo root):
```
.venv/
.superpowers/
__pycache__/
.pytest_cache/
*.db
*.db-wal
*.db-shm
```
`backend/requirements.txt`:
```
fastapi==0.156.8
uvicorn==0.54.0
SQLAlchemy==2.1.5
itsdangerous==2.2.0
pydantic==2.14.1
pytest==9.1.1
httpx==0.28.1
```
`backend/pytest.ini`:
```
[pytest]
testpaths = tests
pythonpath = .
```
`backend/rinaaz/__init__.py`: an empty file.

- [ ] **Step 3: Install and verify the toolchain**

```bash
pip install -r requirements.txt
python -c "import rinaaz, fastapi, sqlalchemy; print('ok')"
pytest -q
```
Expected: `ok`, then `no tests ran` (exit code 5 is fine here).

- [ ] **Step 4: Commit**

```bash
git add .gitignore backend
git commit -m "chore: scaffold backend"
```

### Task 2: Calculation engine (`calc.py`)

**Files:**
- Create: `backend/rinaaz/calc.py`
- Test: `backend/tests/test_calc.py`

**Interfaces:**
- Produces: `d(value)->Decimal`, `inches_to_mm`, `mm_to_inches`, `round_rupees(amount)->int`, `plate_weight_kg(side_a_in, side_b_in, thickness_mm, pieces, density)->Decimal`, `order_figures(width_in, height_in, thickness_mm, pieces, weight_kg, price_per_kg, density, sheet_cost_per_kg, scrap_per_kg)->OrderFigures`, `estimate_figures(pieces, side_a_in, side_b_in, thickness_mm, density, sell_per_kg, sheet_cost_per_kg, scrap_per_kg, loss_share)->EstimateFigures`.
- `OrderFigures` fields: `sheet_weight_kg, amount_rupees:int, sheet_cost, waste_kg, margin, scrap_value, profit, negative_waste:bool`. `EstimateFigures` fields: `total_weight_kg, usable_weight_kg, loss_weight_kg, sell_value, material_cost, margin, scrap_value, margin_incl_scrap`.
- All invalid input raises `ValueError`.

- [ ] **Step 1: Write the failing test (golden vectors come from the Excel files)**

`backend/tests/test_calc.py`:
```python
from decimal import Decimal as D

import pytest

from rinaaz import calc

TOL = D("1e-9")


def close(actual, expected):
    assert abs(D(actual) - D(expected)) <= TOL, (actual, expected)


def test_unit_conversions():
    assert calc.inches_to_mm(1) == D("25.4")
    assert calc.inches_to_mm(D("0.0625")) == D("1.5875")  # 1/16 in, Weight!Sheet1 AG8
    close(calc.mm_to_inches(1), "0.03937007874015748")  # Weight!Sheet6 C11


def test_round_rupees_half_up():
    assert calc.round_rupees("1449.50") == 1450
    assert calc.round_rupees("1449.49") == 1449
    assert calc.round_rupees(0) == 0


def test_order_t1_matches_workbook_row_15():
    """Excel cached values, Record row 15 (density 7.9, rates 70/33). See audit/data/recompute_checks.csv."""
    f = calc.order_figures(12, 48, 2, 2, 10, 145, density="7.9", sheet_cost_per_kg=70, scrap_per_kg=33)
    close(f.sheet_weight_kg, "11.742944256")
    assert f.amount_rupees == 1450
    close(f.sheet_cost, "822.00609792")
    close(f.waste_kg, "1.742944256")
    close(f.margin, "627.99390208")
    close(f.scrap_value, "57.517160448")
    close(f.profit, "685.511062528")
    assert f.negative_waste is False


def test_order_negative_waste_is_flagged_not_blocked():
    f = calc.order_figures(12, 48, 2, 2, 20, 145, "7.9", 70, 33)
    assert f.negative_waste is True
    close(f.waste_kg, "-8.257055744")


def test_order_amount_is_rounded_to_rupees_but_profit_uses_billed_amount():
    f = calc.order_figures(12, 48, 2, 2, "10.333", 145, "7.9", 70, 33)
    assert f.amount_rupees == 1498  # 145 * 10.333 = 1498.285
    close(f.margin, D(1498) - f.sheet_cost)


@pytest.mark.parametrize("kwargs", [
    dict(width_in=0), dict(height_in=-1), dict(thickness_mm=0), dict(pieces=0),
    dict(pieces="1.5"), dict(weight_kg=0), dict(price_per_kg=0), dict(density=0),
    dict(sheet_cost_per_kg=-1), dict(scrap_per_kg=-1),
])
def test_order_rejects_invalid_inputs(kwargs):
    base = dict(width_in=12, height_in=48, thickness_mm=2, pieces=2, weight_kg=10,
                price_per_kg=145, density="7.9", sheet_cost_per_kg=70, scrap_per_kg=33)
    base.update(kwargs)
    with pytest.raises(ValueError):
        calc.order_figures(**base)


def test_estimate_t2_matches_weight_sheet1():
    """Weight!Sheet1 F21..G29 cached values (density 8.2, 70% usable = 30% loss)."""
    f = calc.estimate_figures(pieces=2, side_a_in=9, side_b_in=88, thickness_mm=3, density="8.2",
                              sell_per_kg=200, sheet_cost_per_kg=86, scrap_per_kg=33, loss_share="0.3")
    close(f.total_weight_kg, "25.139562624")
    close(f.usable_weight_kg, "17.5976938368")
    close(f.loss_weight_kg, "7.5418687872")
    close(f.sell_value, "3519.53876736")
    close(f.material_cost, "2162.002385664")
    close(f.margin, "1357.536381696")
    close(f.scrap_value, "248.8816699776")
    close(f.margin_incl_scrap, "1606.4180516736")


@pytest.mark.parametrize("loss", ["-0.1", "1", "1.5"])
def test_estimate_rejects_bad_loss_share(loss):
    with pytest.raises(ValueError):
        calc.estimate_figures(1, 10, 10, 2, "8.2", 100, 80, 30, loss)
```

- [ ] **Step 2: Run it and watch it fail**

Run (from `backend/`): `pytest tests/test_calc.py -q`
Expected: collection error `ModuleNotFoundError: No module named 'rinaaz.calc'`

- [ ] **Step 3: Write the implementation**

`backend/rinaaz/calc.py`:
```python
"""Pure business calculations. No database, no web. Mirrors the Excel formulas audited in audit/02_FORMULA_CATALOG.md."""
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal

D = Decimal
INCH_MM = D("25.4")
THOUSAND = D(1000)


def d(value) -> Decimal:
    """Convert int/float/str/Decimal to Decimal without float noise."""
    return value if isinstance(value, Decimal) else D(str(value))


def inches_to_mm(inches) -> Decimal:
    return d(inches) * INCH_MM


def mm_to_inches(mm) -> Decimal:
    return d(mm) / INCH_MM


def round_rupees(amount) -> int:
    """Whole rupees, half-up (owner decision; rounding mode still to be confirmed)."""
    return int(d(amount).quantize(D(1), rounding=ROUND_HALF_UP))


def _positive(name: str, value: Decimal) -> None:
    if value <= 0:
        raise ValueError(f"{name} must be greater than 0")


def plate_weight_kg(side_a_in, side_b_in, thickness_mm, pieces, density) -> Decimal:
    """Excel: =P/1000*Q/1000*H*G*density with P,Q = inches*25.4 (Record!T, Weight!Sheet1!F21)."""
    a, b, t, rho = d(side_a_in), d(side_b_in), d(thickness_mm), d(density)
    n = d(pieces)
    _positive("side A", a)
    _positive("side B", b)
    _positive("thickness", t)
    _positive("density", rho)
    if n < 1 or n != n.to_integral_value():
        raise ValueError("pieces must be a whole number >= 1")
    return inches_to_mm(a) / THOUSAND * inches_to_mm(b) / THOUSAND * n * t * rho


@dataclass(frozen=True)
class OrderFigures:
    sheet_weight_kg: Decimal
    amount_rupees: int
    sheet_cost: Decimal
    waste_kg: Decimal
    margin: Decimal
    scrap_value: Decimal
    profit: Decimal
    negative_waste: bool


def order_figures(width_in, height_in, thickness_mm, pieces, weight_kg, price_per_kg,
                  density, sheet_cost_per_kg, scrap_per_kg) -> OrderFigures:
    """Ledger row chain: Record T, L, W, X, Y, Z, AA. Amount is billed in whole rupees;
    cost, waste, scrap and profit stay unrounded (round only when displaying)."""
    sheet = plate_weight_kg(width_in, height_in, thickness_mm, pieces, density)
    weight, price = d(weight_kg), d(price_per_kg)
    _positive("weight", weight)
    _positive("price per kg", price)
    sheet_rate, scrap_rate = d(sheet_cost_per_kg), d(scrap_per_kg)
    if sheet_rate < 0 or scrap_rate < 0:
        raise ValueError("rates cannot be negative")
    amount = round_rupees(price * weight)
    sheet_cost = sheet * sheet_rate
    waste = sheet - weight
    margin = D(amount) - sheet_cost
    scrap_value = waste * scrap_rate
    return OrderFigures(sheet, amount, sheet_cost, waste, margin, scrap_value,
                        margin + scrap_value, waste < 0)


@dataclass(frozen=True)
class EstimateFigures:
    total_weight_kg: Decimal
    usable_weight_kg: Decimal
    loss_weight_kg: Decimal
    sell_value: Decimal
    material_cost: Decimal
    margin: Decimal
    scrap_value: Decimal
    margin_incl_scrap: Decimal


def estimate_figures(pieces, side_a_in, side_b_in, thickness_mm, density,
                     sell_per_kg, sheet_cost_per_kg, scrap_per_kg, loss_share) -> EstimateFigures:
    """Weight workbook Sheet1: F21, J21, M21, F25, I25, G27, J27, G29.
    loss_share is the fraction lost to cutting (Excel stores usable share 0.7 = loss 0.3)."""
    loss = d(loss_share)
    if not (D(0) <= loss < D(1)):
        raise ValueError("loss share must be from 0 up to (not including) 1")
    total = plate_weight_kg(side_a_in, side_b_in, thickness_mm, pieces, density)
    usable, lost = total * (1 - loss), total * loss
    sell_value = usable * d(sell_per_kg)
    material_cost = total * d(sheet_cost_per_kg)
    margin = sell_value - material_cost
    scrap_value = lost * d(scrap_per_kg)
    return EstimateFigures(total, usable, lost, sell_value, material_cost, margin,
                           scrap_value, margin + scrap_value)
```

- [ ] **Step 4: Run it and watch it pass**

Run (from `backend/`): `pytest tests/test_calc.py -q`
Expected: `19 passed`

- [ ] **Step 5: Commit**

```bash
git add backend/rinaaz/calc.py backend/tests/test_calc.py
git commit -m "feat: calculation engine verified against Excel vectors"
```

### Task 3: Database layer, models and seed data

**Files:**
- Create: `backend/rinaaz/db.py`
- Create: `backend/rinaaz/models.py`
- Create: `backend/tests/conftest.py`
- Test: `backend/tests/test_db.py`

**Interfaces:**
- Produces: `make_engine(url)`, `make_session_factory(engine)`, `init_db(engine)` (creates tables and seeds one `Material` 'Steel' with density 8.2, 11 thickness options, payment modes Phone Pay/Google Pay/Cash), the `DecStr` column type; models `User, Customer, Material, ThicknessOption, PaymentMode, Estimate, Job, Payment, AuditLog`; pytest fixtures `engine`, `session`, `user`.

- [ ] **Step 1: Write the fixtures and the failing tests**

`backend/tests/conftest.py`:
```python
import pytest

from rinaaz.db import init_db, make_engine, make_session_factory
from rinaaz.models import User


@pytest.fixture()
def engine(tmp_path):
    eng = make_engine(f"sqlite:///{tmp_path / 'test.db'}")
    init_db(eng)
    return eng


@pytest.fixture()
def session(engine):
    with make_session_factory(engine)() as s:
        s.add(User(username="owner", password_hash="x", role="owner"))
        s.flush()
        yield s


@pytest.fixture()
def user(session):
    return session.query(User).filter_by(username="owner").one()
```

`backend/tests/test_db.py`:
```python
from datetime import date
from decimal import Decimal

import pytest
from sqlalchemy.exc import IntegrityError

from rinaaz.models import Customer, Job, Material, PaymentMode, ThicknessOption


def test_seed_reference_data(session):
    assert session.query(Material).one().density == Decimal("8.2")
    assert [m.name for m in session.query(PaymentMode).order_by(PaymentMode.id)] == ["Phone Pay", "Google Pay", "Cash"]
    assert Decimal("2.5") in [t.mm for t in session.query(ThicknessOption)]


def test_decimal_round_trips_exactly(session, user):
    c = Customer(name="A", name_key="a")
    session.add(c)
    session.flush()
    j = Job(order_no=1, customer_id=c.id, order_date=date(2026, 10, 21), amount_paise=100, profit=Decimal("685.511062528"),
            created_by=user.id)
    session.add(j)
    session.flush()
    session.expire_all()
    assert session.get(Job, j.id).profit == Decimal("685.511062528")


def test_whole_rupee_constraint(session, user):
    c = Customer(name="A", name_key="a")
    session.add(c)
    session.flush()
    session.add(Job(order_no=1, customer_id=c.id, order_date=date(2026, 10, 21), amount_paise=150, profit=Decimal(0),
                    created_by=user.id))
    with pytest.raises(IntegrityError):
        session.flush()
```

- [ ] **Step 2: Run and watch it fail**

Run (from `backend/`): `pytest tests/test_db.py -q`
Expected: error `ModuleNotFoundError: No module named 'rinaaz.db'`

- [ ] **Step 3: Write the implementation**

`backend/rinaaz/db.py`:
```python
"""Engine, session factory, Decimal-as-text column type, and reference-data seed."""
from decimal import Decimal

from sqlalchemy import String, create_engine, event
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.types import TypeDecorator


class DecStr(TypeDecorator):
    """Store Decimal as TEXT so SQLite never turns it into a float."""
    impl = String
    cache_ok = True

    def process_bind_param(self, value, dialect):
        return None if value is None else str(value if isinstance(value, Decimal) else Decimal(str(value)))

    def process_result_value(self, value, dialect):
        return None if value is None else Decimal(value)


def make_engine(url: str):
    engine = create_engine(url, connect_args={"check_same_thread": False})

    @event.listens_for(engine, "connect")
    def _pragmas(conn, _record):
        cur = conn.cursor()
        cur.execute("PRAGMA foreign_keys=ON")
        cur.execute("PRAGMA journal_mode=WAL")
        cur.close()

    return engine


def make_session_factory(engine) -> sessionmaker[Session]:
    return sessionmaker(engine, expire_on_commit=False)


SEED_THICKNESS_MM = ["1", "1.6", "2", "2.5", "3", "4", "5", "6", "8", "10", "12"]  # Weight!Sheet5 D + Record!AZ
SEED_PAYMENT_MODES = ["Phone Pay", "Google Pay", "Cash"]  # Record!AX17:AX19
DEFAULT_DENSITY = Decimal("8.2")  # owner decision 2026-10-21


def init_db(engine) -> None:
    from rinaaz.models import Base, Material, PaymentMode, ThicknessOption

    Base.metadata.create_all(engine)
    with make_session_factory(engine)() as s:
        if not s.query(Material).count():
            s.add(Material(name="Steel", density=DEFAULT_DENSITY))
        if not s.query(ThicknessOption).count():
            s.add_all(ThicknessOption(mm=Decimal(v)) for v in SEED_THICKNESS_MM)
        if not s.query(PaymentMode).count():
            s.add_all(PaymentMode(name=n) for n in SEED_PAYMENT_MODES)
        s.commit()
```

`backend/rinaaz/models.py`:
```python
"""Tables from audit/08_DATABASE_AND_ARCHITECTURE.md (no import tables: owner chose to start fresh)."""
from datetime import date, datetime, timezone
from decimal import Decimal

from sqlalchemy import JSON, CheckConstraint, Date, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from rinaaz.db import DecStr


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Base(DeclarativeBase):
    pass


class User(Base):
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(primary_key=True)
    username: Mapped[str] = mapped_column(String(64), unique=True)
    password_hash: Mapped[str] = mapped_column(String(200))
    role: Mapped[str] = mapped_column(String(16))  # 'owner' | 'assistant'
    active: Mapped[bool] = mapped_column(default=True)
    __table_args__ = (CheckConstraint("role in ('owner','assistant')", name="ck_user_role"),)


class Customer(Base):
    __tablename__ = "customers"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(120))
    name_key: Mapped[str] = mapped_column(String(120), unique=True)  # lower-case, single-spaced
    phone: Mapped[str | None] = mapped_column(String(32))
    place: Mapped[str | None] = mapped_column(String(80))
    notes: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class Material(Base):
    __tablename__ = "materials"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(64), unique=True)
    density: Mapped[Decimal] = mapped_column(DecStr)


class ThicknessOption(Base):
    __tablename__ = "thickness_options"
    id: Mapped[int] = mapped_column(primary_key=True)
    mm: Mapped[Decimal] = mapped_column(DecStr, unique=True)


class PaymentMode(Base):
    __tablename__ = "payment_modes"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(32), unique=True)


class Estimate(Base):
    __tablename__ = "estimates"
    id: Mapped[int] = mapped_column(primary_key=True)
    customer_id: Mapped[int | None] = mapped_column(ForeignKey("customers.id"))
    created_by: Mapped[int] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    inputs: Mapped[dict] = mapped_column(JSON)   # decimals stored as strings
    results: Mapped[dict] = mapped_column(JSON)


class Job(Base):
    """One ledger row (Record). kind 'extra_cutting' carries only an amount (Sheet6)."""
    __tablename__ = "jobs"
    id: Mapped[int] = mapped_column(primary_key=True)
    order_no: Mapped[int] = mapped_column(Integer, unique=True)
    kind: Mapped[str] = mapped_column(String(16), default="cut")
    customer_id: Mapped[int] = mapped_column(ForeignKey("customers.id"))
    order_date: Mapped[date] = mapped_column(Date)
    width_in: Mapped[Decimal | None] = mapped_column(DecStr)
    height_in: Mapped[Decimal | None] = mapped_column(DecStr)
    thickness_mm: Mapped[Decimal | None] = mapped_column(DecStr)
    pieces: Mapped[int | None] = mapped_column(Integer)
    weight_kg: Mapped[Decimal | None] = mapped_column(DecStr)
    price_per_kg: Mapped[Decimal | None] = mapped_column(DecStr)
    density: Mapped[Decimal | None] = mapped_column(DecStr)
    sheet_cost_per_kg: Mapped[Decimal | None] = mapped_column(DecStr)
    scrap_per_kg: Mapped[Decimal | None] = mapped_column(DecStr)
    amount_paise: Mapped[int] = mapped_column(Integer)
    payment_mode_id: Mapped[int | None] = mapped_column(ForeignKey("payment_modes.id"))
    estimate_id: Mapped[int | None] = mapped_column(ForeignKey("estimates.id"))
    notes: Mapped[str | None] = mapped_column(Text)
    sheet_weight_kg: Mapped[Decimal | None] = mapped_column(DecStr)   # calculated snapshot
    waste_kg: Mapped[Decimal | None] = mapped_column(DecStr)
    sheet_cost: Mapped[Decimal | None] = mapped_column(DecStr)
    scrap_value: Mapped[Decimal | None] = mapped_column(DecStr)
    profit: Mapped[Decimal] = mapped_column(DecStr)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    created_by: Mapped[int] = mapped_column(ForeignKey("users.id"))
    updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    delete_reason: Mapped[str | None] = mapped_column(Text)
    __table_args__ = (
        CheckConstraint("kind in ('cut','extra_cutting')", name="ck_job_kind"),
        CheckConstraint("amount_paise >= 0 and amount_paise % 100 = 0", name="ck_job_whole_rupees"),
    )


class Payment(Base):
    __tablename__ = "payments"
    id: Mapped[int] = mapped_column(primary_key=True)
    customer_id: Mapped[int] = mapped_column(ForeignKey("customers.id"))
    job_id: Mapped[int | None] = mapped_column(ForeignKey("jobs.id"))
    paid_on: Mapped[date] = mapped_column(Date)
    amount_paise: Mapped[int] = mapped_column(Integer)
    mode_id: Mapped[int | None] = mapped_column(ForeignKey("payment_modes.id"))
    note: Mapped[str | None] = mapped_column(Text)
    created_by: Mapped[int] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    __table_args__ = (CheckConstraint("amount_paise > 0", name="ck_payment_positive"),)


class AuditLog(Base):
    __tablename__ = "audit_log"
    id: Mapped[int] = mapped_column(primary_key=True)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    entity: Mapped[str] = mapped_column(String(32))
    entity_id: Mapped[int] = mapped_column(Integer)
    action: Mapped[str] = mapped_column(String(32))
    before: Mapped[dict | None] = mapped_column(JSON)
    after: Mapped[dict | None] = mapped_column(JSON)
```

- [ ] **Step 4: Run and watch it pass**

Run (from `backend/`): `pytest -q`
Expected: `22 passed`

- [ ] **Step 5: Commit**

```bash
git add backend
git commit -m "feat: SQLite models, Decimal text type, seed data"
```

### Task 4: Business services (orders, payments, estimates, dues)

**Files:**
- Create: `backend/rinaaz/services.py`
- Test: `backend/tests/test_services.py`

**Interfaces:**
- Consumes: `calc.order_figures`, `calc.estimate_figures`, `calc.d`, the models from Task 3, fixtures `session`, `user`.
- Produces (all take `s: Session`, `user: User` first): `create_job(s, user, *, customer_name, order_date, width_in, height_in, thickness_mm, pieces, weight_kg, price_per_kg, sheet_cost_per_kg, scrap_per_kg, density=None, payment_mode_id=None, paid=False, estimate_id=None, notes=None)->Job`; `create_extra_cutting(s, user, *, customer_name, order_date, amount_rupees, payment_mode_id=None, paid=False, notes=None)->Job`; `update_job(s, user, job_id, **changes)->Job`; `soft_delete_job(s, user, job_id, reason)`; `get_job(s, job_id)->Job` (raises `NotFound`); `add_payment(s, user, *, customer_id, paid_on, amount_rupees, job_id=None, mode_id=None, note=None)->Payment`; `settle_oldest_first(s, user, *, customer_id, paid_on, amount_rupees, mode_id=None)->list[Payment]`; `job_status(s, job)->'PAID'|'DUE'`; `paid_paise(s, job_id)->int`; `customer_balance(s, customer_id)->dict`; `dues(s)->list[dict]`; `save_estimate(s, user, *, customer_name, **inputs)->Estimate`; `default_density(s)->Decimal`; `customer_key(name)->str`; `get_or_create_customer(s, user, name)->Customer`.
- Services never commit; the caller owns the transaction. Invalid input raises `ValueError` before anything is written.

- [ ] **Step 1: Write the failing test**

`backend/tests/test_services.py`:
```python
from datetime import date
from decimal import Decimal

import pytest
from sqlalchemy import select

from rinaaz import services as svc
from rinaaz.models import AuditLog, Job

T1 = dict(customer_name="Test Customer A", order_date=date(2026, 10, 21), width_in=12, height_in=48, thickness_mm=2, pieces=2,
          weight_kg=10, price_per_kg=145, sheet_cost_per_kg=70, scrap_per_kg=33, density="7.9")


def test_create_job_matches_workbook_row_and_audits(session, user):
    job = svc.create_job(session, user, **T1)
    assert job.order_no == 1 and job.amount_paise == 145000
    assert abs(job.profit - Decimal("685.511062528")) < Decimal("1e-9")
    assert svc.job_status(session, job) == "DUE"
    log = session.scalars(select(AuditLog).where(AuditLog.entity == "job")).one()
    assert log.action == "create" and log.after["order_no"] == 1


def test_density_defaults_to_8_2(session, user):
    args = {k: v for k, v in T1.items() if k != "density"}
    assert svc.create_job(session, user, **args).density == Decimal("8.2")


def test_order_numbers_are_never_reused_after_delete(session, user):
    a = svc.create_job(session, user, **T1)
    svc.soft_delete_job(session, user, a.id, "entered twice")
    b = svc.create_job(session, user, **T1)
    assert (a.order_no, b.order_no) == (1, 2)


def test_customer_names_are_matched_case_and_space_insensitively(session, user):
    a = svc.create_job(session, user, **T1)
    b = svc.create_job(session, user, **{**T1, "customer_name": "  test customer a  "})
    assert a.customer_id == b.customer_id


def test_paid_flag_creates_full_payment_and_status_is_derived(session, user):
    job = svc.create_job(session, user, **T1, paid=True)
    assert svc.job_status(session, job) == "PAID"
    assert svc.paid_paise(session, job.id) == 145000


def test_invalid_input_stores_nothing(session, user):
    with pytest.raises(ValueError):
        svc.create_job(session, user, **{**T1, "pieces": 0})
    assert session.query(Job).count() == 0


def test_update_changes_only_named_fields_and_keeps_order_date(session, user):
    job = svc.create_job(session, user, **T1)
    svc.update_job(session, user, job.id, weight_kg="9.5")
    assert job.order_date == date(2026, 10, 21)   # VBA used to re-stamp this; we must not
    assert job.amount_paise == 137800             # 145 * 9.5 = 1377.5 -> 1378 (half-up)
    assert [a.action for a in session.scalars(select(AuditLog).where(AuditLog.entity == "job"))] == ["create", "update"]


def test_update_rejects_unknown_fields(session, user):
    job = svc.create_job(session, user, **T1)
    with pytest.raises(ValueError):
        svc.update_job(session, user, job.id, order_no=99)


def test_deleted_job_is_not_found(session, user):
    job = svc.create_job(session, user, **T1)
    svc.soft_delete_job(session, user, job.id, "test")
    with pytest.raises(svc.NotFound):
        svc.get_job(session, job.id)
    with pytest.raises(ValueError):
        svc.soft_delete_job(session, user, job.id, " ")


def test_extra_cutting_counts_fully_as_profit(session, user):
    job = svc.create_extra_cutting(session, user, customer_name="Test Customer B", order_date=date(2026, 10, 21),
                                   amount_rupees=500)
    assert job.kind == "extra_cutting" and job.profit == Decimal(500) and job.amount_paise == 50000


def test_settle_oldest_first_with_credit_remainder(session, user):
    a = svc.create_job(session, user, **{**T1, "order_date": date(2026, 10, 1)})   # 1450
    b = svc.create_job(session, user, **{**T1, "order_date": date(2026, 10, 2)})   # 1450
    svc.settle_oldest_first(session, user, customer_id=a.customer_id, paid_on=date(2026, 10, 5), amount_rupees=2000)
    assert svc.job_status(session, a) == "PAID"
    assert svc.job_status(session, b) == "DUE"
    assert svc.paid_paise(session, b.id) == 55000
    svc.settle_oldest_first(session, user, customer_id=a.customer_id, paid_on=date(2026, 10, 6), amount_rupees=1000)
    assert svc.job_status(session, b) == "PAID"
    bal = svc.customer_balance(session, a.customer_id)
    assert bal["outstanding_paise"] == -10000   # 1000 - 900 remaining owed = ₹100 credit


def test_dues_lists_only_customers_who_owe(session, user):
    svc.create_job(session, user, **T1)
    svc.create_job(session, user, **{**T1, "customer_name": "Test Customer D"}, paid=True)
    rows = svc.dues(session)
    assert [r["name"] for r in rows] == ["Test Customer A"] and rows[0]["outstanding_paise"] == 145000


def test_payment_must_be_positive(session, user):
    job = svc.create_job(session, user, **T1)
    with pytest.raises(ValueError):
        svc.add_payment(session, user, customer_id=job.customer_id, paid_on=date.today(), amount_rupees=0)


def test_save_estimate_stores_inputs_and_results(session, user):
    e = svc.save_estimate(session, user, customer_name=None, pieces=2, side_a_in=9, side_b_in=88, thickness_mm=3,
                          density="8.2", sell_per_kg=200, sheet_cost_per_kg=86, scrap_per_kg=33, loss_share="0.3")
    assert e.results["total_weight_kg"].startswith("25.139562624")


def test_order_number_collision_is_retried(session, user, monkeypatch):
    svc.create_job(session, user, **T1)                      # takes order_no 1
    numbers = iter([1, 1, 2])                                # simulate two clerks racing for the same number
    monkeypatch.setattr(svc, "_next_order_no", lambda s: next(numbers))
    assert svc.create_job(session, user, **T1).order_no == 2
```

- [ ] **Step 2: Run and watch it fail**

Run (from `backend/`): `pytest tests/test_services.py -q`
Expected: error `ModuleNotFoundError: No module named 'rinaaz.services'`

- [ ] **Step 3: Write the implementation**

`backend/rinaaz/services.py`:
```python
"""Business operations. Every write also writes an audit row. Callers own the transaction (commit/rollback)."""
from datetime import date, datetime, timezone
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from rinaaz import calc
from rinaaz.models import AuditLog, Customer, Estimate, Job, Material, Payment, User


class NotFound(Exception):
    pass


def _json(value):
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    return value


def snapshot(obj, fields) -> dict:
    return {f: _json(getattr(obj, f)) for f in fields}


JOB_FIELDS = ["order_no", "kind", "customer_id", "order_date", "width_in", "height_in", "thickness_mm", "pieces",
              "weight_kg", "price_per_kg", "density", "sheet_cost_per_kg", "scrap_per_kg", "amount_paise",
              "payment_mode_id", "estimate_id", "notes", "profit", "deleted_at", "delete_reason"]


def audit(s: Session, user: User | None, entity: str, entity_id: int, action: str, before=None, after=None) -> None:
    s.add(AuditLog(user_id=user.id if user else None, entity=entity, entity_id=entity_id, action=action,
                   before=before, after=after))


def default_density(s: Session) -> Decimal:
    return s.scalars(select(Material).order_by(Material.id)).first().density


def customer_key(name: str) -> str:
    return " ".join(name.split()).lower()


def get_or_create_customer(s: Session, user: User, name: str) -> Customer:
    key = customer_key(name)
    if not key:
        raise ValueError("customer name is required")
    found = s.scalars(select(Customer).where(Customer.name_key == key)).first()
    if found:
        return found
    c = Customer(name=" ".join(name.split()), name_key=key)
    s.add(c)
    s.flush()
    audit(s, user, "customer", c.id, "create", after={"name": c.name})
    return c


def _next_order_no(s: Session) -> int:
    # Soft-deleted rows stay in the table, so numbers are never reused. Unique constraint guards races.
    return (s.scalar(select(func.max(Job.order_no))) or 0) + 1


def _fill_cut_figures(job: Job) -> None:
    f = calc.order_figures(job.width_in, job.height_in, job.thickness_mm, job.pieces, job.weight_kg,
                           job.price_per_kg, job.density, job.sheet_cost_per_kg, job.scrap_per_kg)
    job.amount_paise = f.amount_rupees * 100
    job.sheet_weight_kg, job.waste_kg, job.sheet_cost = f.sheet_weight_kg, f.waste_kg, f.sheet_cost
    job.scrap_value, job.profit = f.scrap_value, f.profit


def _insert_job(s: Session, user: User, job: Job, paid: bool) -> Job:
    for _ in range(3):
        job.order_no = _next_order_no(s)
        try:
            with s.begin_nested():
                s.add(job)
                s.flush()
            break
        except IntegrityError:
            s.expunge(job) if job in s else None
    else:
        raise RuntimeError("could not allocate an order number")
    audit(s, user, "job", job.id, "create", after=snapshot(job, JOB_FIELDS))
    if paid:
        add_payment(s, user, customer_id=job.customer_id, job_id=job.id, paid_on=job.order_date,
                    amount_rupees=job.amount_paise // 100, mode_id=job.payment_mode_id)
    return job


def create_job(s: Session, user: User, *, customer_name: str, order_date: date, width_in, height_in, thickness_mm,
               pieces: int, weight_kg, price_per_kg, sheet_cost_per_kg, scrap_per_kg, density=None,
               payment_mode_id: int | None = None, paid: bool = False, estimate_id: int | None = None,
               notes: str | None = None) -> Job:
    customer = get_or_create_customer(s, user, customer_name)
    job = Job(kind="cut", customer_id=customer.id, order_date=order_date, width_in=calc.d(width_in),
              height_in=calc.d(height_in), thickness_mm=calc.d(thickness_mm), pieces=pieces,
              weight_kg=calc.d(weight_kg), price_per_kg=calc.d(price_per_kg),
              density=calc.d(density) if density is not None else default_density(s),
              sheet_cost_per_kg=calc.d(sheet_cost_per_kg), scrap_per_kg=calc.d(scrap_per_kg),
              payment_mode_id=payment_mode_id, estimate_id=estimate_id, notes=notes, created_by=user.id,
              amount_paise=0, profit=Decimal(0))
    _fill_cut_figures(job)  # raises ValueError on invalid input before anything is stored
    return _insert_job(s, user, job, paid)


def create_extra_cutting(s: Session, user: User, *, customer_name: str, order_date: date, amount_rupees: int,
                         payment_mode_id: int | None = None, paid: bool = False, notes: str | None = None) -> Job:
    """Workbook Sheet6 'Extra Cutting': income counted wholly as profit (Record!AD21 adds Sheet6!F4)."""
    if amount_rupees <= 0:
        raise ValueError("amount must be greater than 0")
    customer = get_or_create_customer(s, user, customer_name)
    job = Job(kind="extra_cutting", customer_id=customer.id, order_date=order_date, amount_paise=amount_rupees * 100,
              profit=Decimal(amount_rupees), payment_mode_id=payment_mode_id, notes=notes, created_by=user.id)
    return _insert_job(s, user, job, paid)


EDITABLE = {"order_date", "width_in", "height_in", "thickness_mm", "pieces", "weight_kg", "price_per_kg",
            "density", "sheet_cost_per_kg", "scrap_per_kg", "payment_mode_id", "notes"}
DECIMAL_FIELDS = {"width_in", "height_in", "thickness_mm", "weight_kg", "price_per_kg", "density",
                  "sheet_cost_per_kg", "scrap_per_kg"}


def get_job(s: Session, job_id: int) -> Job:
    job = s.get(Job, job_id)
    if job is None or job.deleted_at is not None:
        raise NotFound(f"job {job_id}")
    return job


def update_job(s: Session, user: User, job_id: int, **changes) -> Job:
    """Only fields named in `changes` are touched, so editing a customer or weight never re-dates the order."""
    job = get_job(s, job_id)
    if job.kind != "cut":
        raise ValueError("only cut orders can be edited with update_job")
    unknown = set(changes) - EDITABLE
    if unknown:
        raise ValueError(f"cannot edit: {sorted(unknown)}")
    before = snapshot(job, JOB_FIELDS)
    for k, v in changes.items():
        setattr(job, k, calc.d(v) if k in DECIMAL_FIELDS else v)
    _fill_cut_figures(job)
    job.updated_at = datetime.now(timezone.utc)
    audit(s, user, "job", job.id, "update", before=before, after=snapshot(job, JOB_FIELDS))
    return job


def soft_delete_job(s: Session, user: User, job_id: int, reason: str) -> None:
    if not reason.strip():
        raise ValueError("a reason is required")
    job = get_job(s, job_id)
    before = snapshot(job, JOB_FIELDS)
    job.deleted_at, job.delete_reason = datetime.now(timezone.utc), reason.strip()
    audit(s, user, "job", job.id, "delete", before=before, after=snapshot(job, JOB_FIELDS))


def add_payment(s: Session, user: User, *, customer_id: int, paid_on: date, amount_rupees: int,
                job_id: int | None = None, mode_id: int | None = None, note: str | None = None) -> Payment:
    if amount_rupees <= 0:
        raise ValueError("payment must be greater than 0")
    p = Payment(customer_id=customer_id, job_id=job_id, paid_on=paid_on, amount_paise=amount_rupees * 100,
                mode_id=mode_id, note=note, created_by=user.id)
    s.add(p)
    s.flush()
    audit(s, user, "payment", p.id, "create", after=snapshot(p, ["customer_id", "job_id", "paid_on", "amount_paise"]))
    return p


def paid_paise(s: Session, job_id: int) -> int:
    return s.scalar(select(func.coalesce(func.sum(Payment.amount_paise), 0)).where(Payment.job_id == job_id))


def job_status(s: Session, job: Job) -> str:
    """Derived, never typed: PAID when linked payments cover the amount (replaces the PAID/Paid/Due column)."""
    return "PAID" if paid_paise(s, job.id) >= job.amount_paise else "DUE"


def settle_oldest_first(s: Session, user: User, *, customer_id: int, paid_on: date, amount_rupees: int,
                        mode_id: int | None = None) -> list[Payment]:
    """Apply a customer payment to unpaid orders oldest-first; any remainder is kept as unallocated credit."""
    if amount_rupees <= 0:
        raise ValueError("payment must be greater than 0")
    remaining = amount_rupees * 100
    made = []
    jobs = s.scalars(select(Job).where(Job.customer_id == customer_id, Job.deleted_at.is_(None))
                     .order_by(Job.order_date, Job.order_no)).all()
    for job in jobs:
        owed = job.amount_paise - paid_paise(s, job.id)
        if owed <= 0 or remaining <= 0:
            continue
        part = min(owed, remaining)
        made.append(add_payment(s, user, customer_id=customer_id, job_id=job.id, paid_on=paid_on,
                                amount_rupees=part // 100, mode_id=mode_id))
        remaining -= part
    if remaining > 0:
        made.append(add_payment(s, user, customer_id=customer_id, job_id=None, paid_on=paid_on,
                                amount_rupees=remaining // 100, mode_id=mode_id, note="unallocated credit"))
    return made


def customer_balance(s: Session, customer_id: int) -> dict:
    invoiced = s.scalar(select(func.coalesce(func.sum(Job.amount_paise), 0))
                        .where(Job.customer_id == customer_id, Job.deleted_at.is_(None)))
    paid = s.scalar(select(func.coalesce(func.sum(Payment.amount_paise), 0)).where(Payment.customer_id == customer_id))
    return {"invoiced_paise": invoiced, "paid_paise": paid, "outstanding_paise": invoiced - paid}


def dues(s: Session) -> list[dict]:
    rows = []
    for c in s.scalars(select(Customer).order_by(Customer.name)):
        b = customer_balance(s, c.id)
        if b["outstanding_paise"] > 0:
            rows.append({"customer_id": c.id, "name": c.name, **b})
    return sorted(rows, key=lambda r: -r["outstanding_paise"])


def save_estimate(s: Session, user: User, *, customer_name: str | None, **inputs) -> Estimate:
    """inputs: pieces, side_a_in, side_b_in, thickness_mm, density, sell_per_kg, sheet_cost_per_kg, scrap_per_kg, loss_share"""
    f = calc.estimate_figures(**inputs)
    customer = get_or_create_customer(s, user, customer_name) if customer_name else None
    e = Estimate(customer_id=customer.id if customer else None, created_by=user.id,
                 inputs={k: str(calc.d(v)) for k, v in inputs.items()},
                 results={k: str(v) for k, v in f.__dict__.items()})
    s.add(e)
    s.flush()
    audit(s, user, "estimate", e.id, "create", after={"inputs": e.inputs})
    return e
```

- [ ] **Step 4: Run and watch it pass**

Run (from `backend/`): `pytest -q`
Expected: `37 passed`

- [ ] **Step 5: Commit**

```bash
git add backend
git commit -m "feat: order, payment, estimate services with audit trail"
```

### Task 5: Reports (totals, weekly profit, monthly income)

**Files:**
- Create: `backend/rinaaz/reports.py`
- Test: `backend/tests/test_reports.py`

**Interfaces:**
- Consumes: `services.paid_paise`, the `Job` model, and the `T1` constant imported from `tests.test_services`.
- Produces: `summary(s, start, end)->dict` with keys `income_paise, paid_paise, due_paise, profit, scrap_value, scrap_weight_kg, sheet_weight_kg, orders` (range is `start <= order_date < end`); `weekly_profit(s, start, weeks)->list[{week_start, profit}]`; `monthly_income(s, year)->list[{month, income_paise}]` (12 entries).

- [ ] **Step 1: Write the failing test**

`backend/tests/test_reports.py`:
```python
from datetime import date
from decimal import Decimal

from rinaaz import reports, services as svc
from tests.test_services import T1


def test_summary_covers_rows_the_excel_totals_missed(session, user):
    """Excel's Total Scrap weight summed rows 15-166 only; here every order counts."""
    for i in range(200):
        svc.create_job(session, user, **{**T1, "customer_name": f"C{i}"}, paid=(i % 2 == 0))
    s = reports.summary(session, date(2026, 10, 1), date(2026, 11, 1))
    assert s["orders"] == 200 and s["income_paise"] == 200 * 145000
    assert s["paid_paise"] == 100 * 145000 and s["due_paise"] == 100 * 145000
    assert abs(s["scrap_weight_kg"] - 200 * Decimal("1.742944256")) < Decimal("1e-6")
    assert abs(s["profit"] - 200 * Decimal("685.511062528")) < Decimal("1e-6")


def test_summary_excludes_deleted_and_out_of_range(session, user):
    a = svc.create_job(session, user, **T1)
    svc.create_job(session, user, **{**T1, "order_date": date(2026, 9, 30)})
    svc.soft_delete_job(session, user, a.id, "dup")
    assert reports.summary(session, date(2026, 10, 1), date(2026, 11, 1))["orders"] == 0


def test_extra_cutting_adds_to_profit_and_income(session, user):
    svc.create_job(session, user, **T1)
    svc.create_extra_cutting(session, user, customer_name="Test Customer B", order_date=date(2026, 10, 21), amount_rupees=500)
    s = reports.summary(session, date(2026, 10, 1), date(2026, 11, 1))
    assert s["income_paise"] == 145000 + 50000
    assert abs(s["profit"] - (Decimal("685.511062528") + 500)) < Decimal("1e-9")


def test_weekly_buckets_include_start_and_exclude_next_start(session, user):
    svc.create_job(session, user, **{**T1, "order_date": date(2025, 8, 1)})
    svc.create_job(session, user, **{**T1, "order_date": date(2025, 8, 8)})   # belongs to week 2
    w = reports.weekly_profit(session, date(2025, 8, 1), 2)
    assert [round(x["profit"], 3) for x in w] == [Decimal("685.511"), Decimal("685.511")]


def test_monthly_income_buckets(session, user):
    svc.create_job(session, user, **{**T1, "order_date": date(2026, 12, 31)})
    svc.create_job(session, user, **{**T1, "order_date": date(2026, 1, 1)})
    m = reports.monthly_income(session, 2026)
    assert m[0]["income_paise"] == 145000 and m[11]["income_paise"] == 145000 and m[5]["income_paise"] == 0
```

- [ ] **Step 2: Run and watch it fail**

Run (from `backend/`): `pytest tests/test_reports.py -q`
Expected: error `ModuleNotFoundError: No module named 'rinaaz.reports'`

- [ ] **Step 3: Write the implementation**

`backend/rinaaz/reports.py`:
```python
"""Dashboard totals computed over ALL rows in the period (the Excel totals stopped at fixed row limits).
ponytail: aggregates in Python because Decimals are stored as text; fine for thousands of rows, move to SQL if it slows."""
from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from rinaaz.models import Job
from rinaaz.services import paid_paise


def _jobs(s: Session, start: date, end: date) -> list[Job]:
    """Jobs with start <= order_date < end, not deleted."""
    return list(s.scalars(select(Job).where(Job.deleted_at.is_(None), Job.order_date >= start, Job.order_date < end)))


def summary(s: Session, start: date, end: date) -> dict:
    jobs = _jobs(s, start, end)
    paid_amount = sum(j.amount_paise for j in jobs if paid_paise(s, j.id) >= j.amount_paise)
    income = sum(j.amount_paise for j in jobs)
    zero = Decimal(0)
    return {
        "income_paise": income,
        "paid_paise": paid_amount,
        "due_paise": income - paid_amount,
        "profit": sum((j.profit for j in jobs), zero),
        "scrap_value": sum((j.scrap_value or zero for j in jobs), zero),
        "scrap_weight_kg": sum((j.waste_kg or zero for j in jobs), zero),
        "sheet_weight_kg": sum((j.sheet_weight_kg or zero for j in jobs), zero),
        "orders": len(jobs),
    }


def weekly_profit(s: Session, start: date, weeks: int) -> list[dict]:
    """Seven-day buckets [start+7i, start+7(i+1)), like Record!AH30:AI46 SUMIFS(>= start, < next)."""
    out = []
    for i in range(weeks):
        a = start + timedelta(days=7 * i)
        out.append({"week_start": a, "profit": sum((j.profit for j in _jobs(s, a, a + timedelta(days=7))), Decimal(0))})
    return out


def monthly_income(s: Session, year: int) -> list[dict]:
    """Twelve calendar months of billed income (replaces the broken Record!AE50:AE61)."""
    out = []
    for m in range(1, 13):
        a = date(year, m, 1)
        b = date(year + (m == 12), m % 12 + 1, 1)
        out.append({"month": m, "income_paise": sum(j.amount_paise for j in _jobs(s, a, b))})
    return out
```

- [ ] **Step 4: Run and watch it pass**

Run (from `backend/`): `pytest -q`
Expected: `42 passed`

- [ ] **Step 5: Commit**

```bash
git add backend
git commit -m "feat: dashboard reports computed over all rows"
```

### Task 6: Password hashing

**Files:**
- Create: `backend/rinaaz/security.py`
- Test: `backend/tests/test_security.py`

**Interfaces:**
- Produces: `hash_password(password)->str` (format `scrypt$<salt hex>$<digest hex>`), `verify_password(password, stored)->bool` (False for malformed input).

- [ ] **Step 1: Write the failing test**

`backend/tests/test_security.py`:
```python
from rinaaz.security import hash_password, verify_password


def test_hash_verifies_only_the_right_password():
    h = hash_password("s3cret")
    assert verify_password("s3cret", h)
    assert not verify_password("wrong", h)


def test_hashes_are_salted_and_garbage_is_rejected():
    assert hash_password("a") != hash_password("a")
    assert not verify_password("a", "x") and not verify_password("a", "bcrypt$aa$bb")
```

- [ ] **Step 2: Run and watch it fail**

Run (from `backend/`): `pytest tests/test_security.py -q`
Expected: error `ModuleNotFoundError: No module named 'rinaaz.security'`

- [ ] **Step 3: Write the implementation**

`backend/rinaaz/security.py`:
```python
"""Password hashing with the standard library (scrypt). No extra dependency needed on a LAN app."""
import hashlib
import hmac
import os

_N, _R, _P = 2**14, 8, 1


def hash_password(password: str) -> str:
    salt = os.urandom(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, n=_N, r=_R, p=_P)
    return f"scrypt${salt.hex()}${digest.hex()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        scheme, salt_hex, digest_hex = stored.split("$")
        if scheme != "scrypt":
            return False
        digest = hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt_hex), n=_N, r=_R, p=_P)
    except ValueError:
        return False
    return hmac.compare_digest(digest.hex(), digest_hex)
```

- [ ] **Step 4: Run and watch it pass**

Run (from `backend/`): `pytest -q`
Expected: `44 passed`

- [ ] **Step 5: Commit**

```bash
git add backend
git commit -m "feat: scrypt password hashing"
```

### Task 7: HTTP API, user-creation command and server entry point

**Files:**
- Create: `backend/rinaaz/api.py`
- Create: `backend/rinaaz/cli.py`
- Create: `backend/rinaaz/main.py`
- Test: `backend/tests/test_api.py`

**Interfaces:**
- Consumes: everything from Tasks 2-6.
- Produces `create_app(database_url, secret_key)->FastAPI`; `cli.create_user(db_url, username, role, password)`; `main.app` (needs env `RINAAZ_SECRET`; optional `RINAAZ_DB`, default `sqlite:///rinaaz.db`).
- Routes (JSON, prefix `/api`): `POST /login`, `POST /logout`, `GET /me`, `GET /reference`, `POST /calc/order`, `POST /calc/estimate`, `GET|POST /customers`, `POST /jobs`, `POST /jobs/extra`, `GET /jobs` (filters `start,end,customer_id,status,limit`), `GET|PATCH /jobs/{id}`, `POST /jobs/{id}/delete` (owner, body `{reason}`), `POST /payments` (omit `job_id` to settle oldest-first), `GET /dues`, `POST /estimates`, `GET /estimates/{id}`, owner-only `GET /reports/summary|weekly|monthly`.
- Status codes: 401 not logged in, 403 wrong role, 404 missing, 422 invalid input. Decimals in responses are JSON numbers; money is returned as integer rupees (`amount_rupees`) or paise (`*_paise`).

- [ ] **Step 1: Write the failing test**

`backend/tests/test_api.py`:
```python
import pytest
from fastapi.testclient import TestClient

from rinaaz.api import create_app
from rinaaz.cli import create_user

JOB = dict(customer_name="Test Customer A", order_date="2026-10-21", width_in=12, height_in=48, thickness_mm=2, pieces=2,
           weight_kg=10, price_per_kg=145, sheet_cost_per_kg=70, scrap_per_kg=33, density=7.9)


@pytest.fixture()
def app(tmp_path):
    url = f"sqlite:///{tmp_path / 'api.db'}"
    create_user(url, "owner", "owner", "ownerpass1")
    create_user(url, "asst", "assistant", "asstpass12")
    return create_app(url, secret_key="test-secret-test-secret")


def login(app, user, pw):
    c = TestClient(app)
    assert c.post("/api/login", json={"username": user, "password": pw}).status_code == 200
    return c


@pytest.fixture()
def owner(app):
    return login(app, "owner", "ownerpass1")


@pytest.fixture()
def asst(app):
    return login(app, "asst", "asstpass12")


def test_requires_login(app):
    c = TestClient(app)
    assert c.get("/api/me").status_code == 401
    assert c.post("/api/login", json={"username": "owner", "password": "bad"}).status_code == 401


def test_logout_ends_session(owner):
    owner.post("/api/logout")
    assert owner.get("/api/me").status_code == 401


def test_reference_data(owner):
    r = owner.get("/api/reference").json()
    assert r["density"] == 8.2 and 2.5 in r["thickness_mm"] and len(r["payment_modes"]) == 3


def test_calc_order_preview_matches_workbook(owner):
    body = {k: v for k, v in JOB.items() if k not in ("customer_name", "order_date")}
    r = owner.post("/api/calc/order", json=body).json()
    assert r["amount_rupees"] == 1450 and abs(r["profit"] - 685.511062528) < 1e-6


def test_calc_rejects_bad_input_with_422(owner):
    body = {k: v for k, v in JOB.items() if k not in ("customer_name", "order_date")} | {"pieces": 0}
    assert owner.post("/api/calc/order", json=body).status_code == 422


def test_estimate_preview_and_save(owner):
    body = dict(pieces=2, side_a_in=9, side_b_in=88, thickness_mm=3, density=8.2, sell_per_kg=200,
                sheet_cost_per_kg=86, scrap_per_kg=33, loss_share=0.3)
    assert abs(owner.post("/api/calc/estimate", json=body).json()["total_weight_kg"] - 25.139562624) < 1e-6
    assert owner.post("/api/estimates", json=body).status_code == 201


def test_job_lifecycle_and_assistant_cannot_see_profit(owner, asst):
    created = owner.post("/api/jobs", json=JOB)
    assert created.status_code == 201 and created.json()["status"] == "DUE" and "profit" in created.json()
    jid = created.json()["id"]
    a = asst.get(f"/api/jobs/{jid}").json()
    assert "profit" not in a and "sheet_cost" not in a and "scrap_value" not in a and a["amount_rupees"] == 1450
    assert "profit" not in asst.get("/api/jobs").json()[0]
    assert asst.post("/api/calc/order", json={k: v for k, v in JOB.items() if k not in ("customer_name", "order_date")}
                     ).json().keys().isdisjoint({"profit", "margin", "sheet_cost", "scrap_value"})


def test_assistant_can_create_but_not_delete_or_report(owner, asst):
    jid = asst.post("/api/jobs", json=JOB).json()["id"]
    assert asst.post(f"/api/jobs/{jid}/delete", json={"reason": "x"}).status_code == 403
    assert asst.get("/api/reports/summary", params={"start": "2026-10-01", "end": "2026-11-01"}).status_code == 403
    assert asst.patch(f"/api/jobs/{jid}", json={"density": 7.9}).status_code == 403
    assert owner.post(f"/api/jobs/{jid}/delete", json={"reason": "duplicate"}).status_code == 200
    assert asst.get(f"/api/jobs/{jid}").status_code == 404


def test_patch_keeps_date_and_recomputes(owner):
    jid = owner.post("/api/jobs", json=JOB).json()["id"]
    r = owner.patch(f"/api/jobs/{jid}", json={"weight_kg": 9.5}).json()
    assert r["order_date"] == "2026-10-21" and r["amount_rupees"] == 1378


def test_payment_flow_and_dues(owner):
    j = owner.post("/api/jobs", json=JOB).json()
    assert [d["name"] for d in owner.get("/api/dues").json()] == ["Test Customer A"]
    r = owner.post("/api/payments", json={"customer_id": j["customer_id"], "amount_rupees": 1450})
    assert r.status_code == 201
    assert owner.get(f"/api/jobs/{j['id']}").json()["status"] == "PAID"
    assert owner.get("/api/dues").json() == []
    assert owner.get("/api/jobs", params={"status": "paid"}).json()[0]["id"] == j["id"]


def test_extra_cutting_and_summary(owner):
    owner.post("/api/jobs", json=JOB)
    assert owner.post("/api/jobs/extra", json={"customer_name": "Test Customer B", "order_date": "2026-10-21",
                                               "amount_rupees": 500}).status_code == 201
    s = owner.get("/api/reports/summary", params={"start": "2026-10-01", "end": "2026-11-01"}).json()
    assert s["income_paise"] == 195000 and abs(s["profit"] - 1185.511062528) < 1e-6
    assert len(owner.get("/api/reports/weekly", params={"start": "2026-10-01", "weeks": 4}).json()) == 4
    assert len(owner.get("/api/reports/monthly", params={"year": 2026}).json()) == 12


def test_customer_search(owner):
    owner.post("/api/customers", json={"name": "Test Customer C", "phone": "1"})
    assert [c["name"] for c in owner.get("/api/customers", params={"q": "customer c"}).json()] == ["Test Customer C"]


def test_estimate_can_be_read_back_and_linked_to_an_order(owner):
    body = dict(pieces=2, side_a_in=9, side_b_in=88, thickness_mm=3, sell_per_kg=200, sheet_cost_per_kg=86,
                scrap_per_kg=33, loss_share=0.3)
    eid = owner.post("/api/estimates", json=body).json()["id"]
    got = owner.get(f"/api/estimates/{eid}").json()
    assert got["inputs"]["density"] == "8.2" and owner.get("/api/estimates/999").status_code == 404
    assert owner.post("/api/jobs", json={**JOB, "estimate_id": eid}).status_code == 201
```

- [ ] **Step 2: Run and watch it fail**

Run (from `backend/`): `pytest tests/test_api.py -q`
Expected: error `ModuleNotFoundError: No module named 'rinaaz.api'`

- [ ] **Step 3: Write the implementation**

`backend/rinaaz/api.py`:
```python
"""HTTP API. Thin: parse input, check role, call services/calc/reports, shape output.
Assistants never receive profit, cost or scrap-value fields."""
from datetime import date
from decimal import Decimal
from typing import Annotated

from fastapi import APIRouter, Depends, FastAPI, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session
from starlette.middleware.sessions import SessionMiddleware

from rinaaz import calc, reports, services as svc
from rinaaz.db import init_db, make_engine, make_session_factory
from rinaaz.models import Customer, Estimate, Job, Material, PaymentMode, ThicknessOption, User
from rinaaz.security import verify_password

Num = Decimal  # pydantic v2 reads JSON numbers or strings into Decimal exactly


# ---------- request models ----------
class LoginIn(BaseModel):
    username: str
    password: str


class OrderCalcIn(BaseModel):
    width_in: Num
    height_in: Num
    thickness_mm: Num
    pieces: int
    weight_kg: Num
    price_per_kg: Num
    sheet_cost_per_kg: Num
    scrap_per_kg: Num
    density: Num | None = None


class JobIn(OrderCalcIn):
    customer_name: str
    order_date: date | None = None
    payment_mode_id: int | None = None
    paid: bool = False
    estimate_id: int | None = None
    notes: str | None = None


class JobPatch(BaseModel):
    order_date: date | None = None
    width_in: Num | None = None
    height_in: Num | None = None
    thickness_mm: Num | None = None
    pieces: int | None = None
    weight_kg: Num | None = None
    price_per_kg: Num | None = None
    density: Num | None = None
    sheet_cost_per_kg: Num | None = None
    scrap_per_kg: Num | None = None
    payment_mode_id: int | None = None
    notes: str | None = None


class ExtraIn(BaseModel):
    customer_name: str
    order_date: date | None = None
    amount_rupees: int = Field(gt=0)
    payment_mode_id: int | None = None
    paid: bool = False
    notes: str | None = None


class EstimateIn(BaseModel):
    customer_name: str | None = None
    pieces: int
    side_a_in: Num
    side_b_in: Num
    thickness_mm: Num
    density: Num | None = None
    sell_per_kg: Num
    sheet_cost_per_kg: Num
    scrap_per_kg: Num
    loss_share: Num = Decimal("0.3")


class PaymentIn(BaseModel):
    customer_id: int
    amount_rupees: int = Field(gt=0)
    paid_on: date | None = None
    mode_id: int | None = None
    job_id: int | None = None   # omit to settle oldest orders first


class DeleteIn(BaseModel):
    reason: str


class CustomerIn(BaseModel):
    name: str
    phone: str | None = None
    place: str | None = None


# ---------- app factory ----------
def create_app(database_url: str, secret_key: str) -> FastAPI:
    engine = make_engine(database_url)
    init_db(engine)
    factory = make_session_factory(engine)
    app = FastAPI(title="Rinaaz")
    app.add_middleware(SessionMiddleware, secret_key=secret_key, same_site="lax", https_only=False)
    app.state.engine, app.state.session_factory = engine, factory

    def db():
        with factory() as s:
            try:
                yield s
                s.commit()
            except Exception:
                s.rollback()
                raise

    DB = Annotated[Session, Depends(db)]

    def current_user(request: Request, s: DB) -> User:
        uid = request.session.get("uid")
        user = s.get(User, uid) if uid else None
        if user is None or not user.active:
            raise HTTPException(401, "login required")
        return user

    def owner_only(user: Annotated[User, Depends(current_user)]) -> User:
        if user.role != "owner":
            raise HTTPException(403, "owner only")
        return user

    Me = Annotated[User, Depends(current_user)]
    Owner = Annotated[User, Depends(owner_only)]

    def guarded(fn):
        """Turn service-level validation/lookup errors into 422/404."""
        try:
            return fn()
        except svc.NotFound as e:
            raise HTTPException(404, str(e))
        except ValueError as e:
            raise HTTPException(422, str(e))

    def job_out(s: Session, job: Job, user: User) -> dict:
        out = {
            "id": job.id, "order_no": job.order_no, "kind": job.kind, "customer_id": job.customer_id,
            "customer": s.get(Customer, job.customer_id).name, "order_date": job.order_date,
            "width_in": job.width_in, "height_in": job.height_in, "thickness_mm": job.thickness_mm,
            "pieces": job.pieces, "weight_kg": job.weight_kg, "price_per_kg": job.price_per_kg,
            "density": job.density, "amount_rupees": job.amount_paise // 100,
            "payment_mode_id": job.payment_mode_id, "status": svc.job_status(s, job), "notes": job.notes,
            "sheet_weight_kg": job.sheet_weight_kg, "waste_kg": job.waste_kg,
            "negative_waste": bool(job.waste_kg is not None and job.waste_kg < 0),
        }
        if user.role == "owner":
            out.update(sheet_cost_per_kg=job.sheet_cost_per_kg, scrap_per_kg=job.scrap_per_kg,
                       sheet_cost=job.sheet_cost, scrap_value=job.scrap_value, profit=job.profit)
        return out

    api = APIRouter(prefix="/api")

    # ----- auth -----
    @api.post("/login")
    def login(body: LoginIn, request: Request, s: DB):
        user = s.scalars(select(User).where(User.username == body.username)).first()
        if not user or not user.active or not verify_password(body.password, user.password_hash):
            raise HTTPException(401, "wrong username or password")
        request.session["uid"] = user.id
        return {"username": user.username, "role": user.role}

    @api.post("/logout")
    def logout(request: Request):
        request.session.clear()
        return {"ok": True}

    @api.get("/me")
    def me(user: Me):
        return {"username": user.username, "role": user.role}

    # ----- reference data -----
    @api.get("/reference")
    def reference(user: Me, s: DB):
        return {
            "density": s.scalars(select(Material).order_by(Material.id)).first().density,
            "thickness_mm": [t.mm for t in s.scalars(select(ThicknessOption))],
            "payment_modes": [{"id": m.id, "name": m.name} for m in s.scalars(select(PaymentMode))],
        }

    # ----- live calculation previews (no writes) -----
    @api.post("/calc/order")
    def calc_order(body: OrderCalcIn, user: Me, s: DB):
        f = guarded(lambda: calc.order_figures(
            body.width_in, body.height_in, body.thickness_mm, body.pieces, body.weight_kg, body.price_per_kg,
            body.density or svc.default_density(s), body.sheet_cost_per_kg, body.scrap_per_kg))
        out = {"sheet_weight_kg": f.sheet_weight_kg, "amount_rupees": f.amount_rupees, "waste_kg": f.waste_kg,
               "negative_waste": f.negative_waste}
        if user.role == "owner":
            out.update(sheet_cost=f.sheet_cost, margin=f.margin, scrap_value=f.scrap_value, profit=f.profit)
        return out

    @api.post("/calc/estimate")
    def calc_estimate(body: EstimateIn, user: Me, s: DB):
        f = guarded(lambda: calc.estimate_figures(
            body.pieces, body.side_a_in, body.side_b_in, body.thickness_mm, body.density or svc.default_density(s),
            body.sell_per_kg, body.sheet_cost_per_kg, body.scrap_per_kg, body.loss_share))
        return f.__dict__

    # ----- customers -----
    @api.get("/customers")
    def customers(user: Me, s: DB, q: str = ""):
        stmt = select(Customer).order_by(Customer.name)
        if q:
            stmt = stmt.where(Customer.name_key.contains(svc.customer_key(q)))
        return [{"id": c.id, "name": c.name, "phone": c.phone, "place": c.place} for c in s.scalars(stmt.limit(50))]

    @api.post("/customers")
    def add_customer(body: CustomerIn, user: Me, s: DB):
        c = guarded(lambda: svc.get_or_create_customer(s, user, body.name))
        c.phone, c.place = body.phone or c.phone, body.place or c.place
        return {"id": c.id, "name": c.name}

    # ----- jobs -----
    @api.post("/jobs", status_code=201)
    def create_job(body: JobIn, user: Me, s: DB):
        data = body.model_dump(exclude={"order_date"})
        job = guarded(lambda: svc.create_job(s, user, order_date=body.order_date or date.today(), **data))
        return job_out(s, job, user)

    @api.post("/jobs/extra", status_code=201)
    def create_extra(body: ExtraIn, user: Me, s: DB):
        job = guarded(lambda: svc.create_extra_cutting(
            s, user, **{**body.model_dump(), "order_date": body.order_date or date.today()}))
        return job_out(s, job, user)

    @api.get("/jobs")
    def list_jobs(user: Me, s: DB, start: date | None = None, end: date | None = None, customer_id: int | None = None,
                  status: str | None = None, limit: int = 200):
        stmt = select(Job).where(Job.deleted_at.is_(None)).order_by(Job.order_date.desc(), Job.order_no.desc())
        if start:
            stmt = stmt.where(Job.order_date >= start)
        if end:
            stmt = stmt.where(Job.order_date < end)
        if customer_id:
            stmt = stmt.where(Job.customer_id == customer_id)
        rows = [job_out(s, j, user) for j in s.scalars(stmt)]
        if status:
            rows = [r for r in rows if r["status"] == status.upper()]
        return rows[:limit]

    @api.get("/jobs/{job_id}")
    def get_job(job_id: int, user: Me, s: DB):
        return job_out(s, guarded(lambda: svc.get_job(s, job_id)), user)

    @api.patch("/jobs/{job_id}")
    def patch_job(job_id: int, body: JobPatch, user: Me, s: DB):
        changes = body.model_dump(exclude_none=True)
        if user.role != "owner" and {"sheet_cost_per_kg", "scrap_per_kg", "density"} & set(changes):
            raise HTTPException(403, "owner only")
        return job_out(s, guarded(lambda: svc.update_job(s, user, job_id, **changes)), user)

    @api.post("/jobs/{job_id}/delete")
    def delete_job(job_id: int, body: DeleteIn, user: Owner, s: DB):
        guarded(lambda: svc.soft_delete_job(s, user, job_id, body.reason))
        return {"ok": True}

    # ----- payments & dues -----
    @api.post("/payments", status_code=201)
    def pay(body: PaymentIn, user: Me, s: DB):
        when = body.paid_on or date.today()
        if body.job_id:
            made = [guarded(lambda: svc.add_payment(s, user, customer_id=body.customer_id, job_id=body.job_id,
                                                    paid_on=when, amount_rupees=body.amount_rupees,
                                                    mode_id=body.mode_id))]
        else:
            made = guarded(lambda: svc.settle_oldest_first(s, user, customer_id=body.customer_id, paid_on=when,
                                                           amount_rupees=body.amount_rupees, mode_id=body.mode_id))
        return {"payments": [{"id": p.id, "job_id": p.job_id, "amount_rupees": p.amount_paise // 100} for p in made]}

    @api.get("/dues")
    def dues(user: Me, s: DB):
        return svc.dues(s)

    # ----- estimates -----
    @api.post("/estimates", status_code=201)
    def save_estimate(body: EstimateIn, user: Me, s: DB):
        data = body.model_dump(exclude={"customer_name"})
        data["density"] = body.density or svc.default_density(s)
        e = guarded(lambda: svc.save_estimate(s, user, customer_name=body.customer_name, **data))
        return {"id": e.id, "inputs": e.inputs, "results": e.results}

    @api.get("/estimates/{estimate_id}")
    def get_estimate(estimate_id: int, user: Me, s: DB):
        e = s.get(Estimate, estimate_id)
        if e is None:
            raise HTTPException(404, f"estimate {estimate_id}")
        return {"id": e.id, "customer_id": e.customer_id, "inputs": e.inputs, "results": e.results}

    # ----- reports (owner only: they expose profit) -----
    @api.get("/reports/summary")
    def report_summary(user: Owner, s: DB, start: date, end: date):
        return reports.summary(s, start, end)

    @api.get("/reports/weekly")
    def report_weekly(user: Owner, s: DB, start: date, weeks: int = 12):
        return reports.weekly_profit(s, start, weeks)

    @api.get("/reports/monthly")
    def report_monthly(user: Owner, s: DB, year: int):
        return reports.monthly_income(s, year)

    app.include_router(api)
    return app
```

`backend/rinaaz/cli.py`:
```python
"""python -m rinaaz.cli create-user NAME owner|assistant   (prompts for a password)"""
import argparse
import getpass
import os

from rinaaz.db import init_db, make_engine, make_session_factory
from rinaaz.models import User
from rinaaz.security import hash_password


def create_user(db_url: str, username: str, role: str, password: str) -> None:
    engine = make_engine(db_url)
    init_db(engine)
    with make_session_factory(engine)() as s:
        if s.query(User).filter_by(username=username).first():
            raise SystemExit(f"user {username!r} already exists")
        if len(password) < 8:
            raise SystemExit("password must be at least 8 characters")
        s.add(User(username=username, password_hash=hash_password(password), role=role))
        s.commit()


def main() -> None:
    p = argparse.ArgumentParser()
    sub = p.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("create-user")
    c.add_argument("username")
    c.add_argument("role", choices=["owner", "assistant"])
    c.add_argument("--db", default=os.environ.get("RINAAZ_DB", "sqlite:///rinaaz.db"))
    args = p.parse_args()
    create_user(args.db, args.username, args.role, getpass.getpass("Password: "))
    print("created", args.username)


if __name__ == "__main__":
    main()
```

`backend/rinaaz/main.py`:
```python
"""uvicorn rinaaz.main:app --host 0.0.0.0 --port 8000  (set RINAAZ_DB and RINAAZ_SECRET in the environment)"""
import os

from rinaaz.api import create_app

app = create_app(os.environ.get("RINAAZ_DB", "sqlite:///rinaaz.db"),
                 os.environ["RINAAZ_SECRET"])  # required: a long random string, never committed
```

- [ ] **Step 4: Run the whole suite**

Run (from `backend/`): `pytest -q`
Expected: `57 passed` (plus one harmless `StarletteDeprecationWarning` about httpx)

- [ ] **Step 5: Commit**

```bash
git add backend
git commit -m "feat: JSON API with owner/assistant roles"
```

### Task 8: Authorization hardening and business-rule tests

**Files:**
- Modify: `backend/rinaaz/api.py` (docs disabled; estimate masking)
- Create: `backend/tests/golden_vectors.json`, `backend/tests/test_golden.py`, `backend/tests/test_business_rules.py`, `backend/tests/test_authorization.py`

**Interfaces:**
- Consumes: the finished API and services (Tasks 2-7); fixtures `session`, `user` (conftest) and the `app`/`owner`/`asst` fixtures pattern from `tests/test_api.py` (copy the three fixtures and `login()` into a shared `tests/conftest.py` addition named `api_app`, `api_owner`, `api_asst` rather than importing from `test_api.py`).
- Produces: `api.create_app` with `docs_url=None, redoc_url=None, openapi_url=None`; a private helper inside `create_app`, `mask_estimate(user, inputs, results) -> (inputs, results)`, that for role `assistant` drops `sheet_cost_per_kg` and `scrap_per_kg` from inputs and `material_cost`, `margin`, `scrap_value`, `margin_incl_scrap` from results (owner: unchanged), applied to `POST /calc/estimate` (response is the results dict only), `POST /estimates` and `GET /estimates/{id}`.

Follow TDD: write each new test first; the tests for NEW behaviour (docs disabled, estimate masking) must be seen failing before the `api.py` change; the others characterize behaviour that already exists and must pass immediately (state this in the report).

- [ ] **Step 1: `golden_vectors.json` and `test_golden.py`.** The JSON holds two objects with Excel's cached values (numbers only, no personal data):
  - `order_row15`: inputs `width_in 12, height_in 48, thickness_mm 2, pieces 2, weight_kg 10, price_per_kg 145, density "7.9", sheet_cost_per_kg 70, scrap_per_kg 33`; expected `sheet_weight_kg 11.742944255999998, amount_rupees 1450, sheet_cost 822.0060979199999, waste_kg 1.7429442559999977, margin 627.9939020800001, scrap_value 57.51716044799993, profit 685.511062528`.
  - `estimator_sheet1`: inputs `pieces 2, side_a_in 9, side_b_in 88, thickness_mm 3, density "8.2", sell_per_kg 200, sheet_cost_per_kg 86, scrap_per_kg 33, loss_share "0.3"`; expected `total_weight_kg 25.139562624, usable_weight_kg 17.597693836799998, loss_weight_kg 7.541868787200001, sell_value 3519.5387673599994, material_cost 2162.002385664, margin 1357.5363816959994, scrap_value 248.881669977600, margin_incl_scrap 1606.41805167359`.
  `test_golden.py` loads the JSON and asserts every field within `1e-9` through (a) `calc.order_figures` / `calc.estimate_figures`, and (b) the owner API (`/api/calc/order`, `/api/calc/estimate`, and `/api/jobs` for the order vector, comparing `amount_rupees`, `sheet_weight_kg`, `waste_kg`, `profit`).
- [ ] **Step 2: payments and dues (`test_business_rules.py`, service level, `session`/`user` fixtures, order T1 from `tests/test_services.py`).** Tests: (a) partial payment: pay 500 on a 1450 order -> `DUE`, `customer_balance.outstanding_paise == 95000`; pay 950 more -> `PAID`, outstanding 0, `dues()` empty; (b) overpayment linked to an order: pay 2000 on a 1450 order via `add_payment(job_id=...)` -> `PAID`, outstanding `-55000` (credit), customer absent from `dues()`; (c) `settle_oldest_first` of more than all owed leaves one unallocated payment (`job_id is None`) equal to the remainder; (d) characterization of R4: after (b), a new 1450 order is `DUE` while `customer_balance.outstanding_paise == 90000`, with a comment `# R4: credit is not auto-applied; unresolved with owner`; (e) payments of 0 or negative rupees raise `ValueError` and write nothing; (f) a payment cannot be attached to a deleted order (expect `svc.NotFound` — if the current code allows it, that is a defect: report it, then fix by validating the job in `add_payment` with the test written first).
- [ ] **Step 3: deletion and audit (`test_business_rules.py`).** Tests: deleted order disappears from `get_job`, `list` via API, `dues()`, `customer_balance.invoiced`, and `reports.summary`; its payments remain and show as credit (assert the actual numbers); empty/blank delete reason raises `ValueError`; deleting twice raises `NotFound`; audit history for one order after create -> update(weight) -> delete is exactly `["create","update","delete"]` in order, with `update.before["weight_kg"] == "10"` and `update.after["weight_kg"] == "9.5"`, `delete.after["deleted_at"]` not None, and `user_id` equal to the acting user; payment creation writes an audit row with `amount_paise`; no audit row is written when a service call raises `ValueError`.
- [ ] **Step 4: authorization matrix (`test_authorization.py`, API level).** Using TestClient: (a) anonymous: every route under `/api` except `POST /api/login` returns 401 (parametrize the full route list); (b) assistant: `GET /api/reports/summary|weekly|monthly` and `POST /api/jobs/{id}/delete` return 403; `PATCH` with `density`, `sheet_cost_per_kg` or `scrap_per_kg` returns 403; all other routes succeed; (c) owner: all succeed; (d) **leak scan**: for assistant responses of `GET /api/jobs`, `GET /api/jobs/{id}`, `POST /api/jobs`, `PATCH /api/jobs/{id}`, `POST /api/jobs/extra`, `POST /api/calc/order`, `POST /api/calc/estimate`, `POST /api/estimates`, `GET /api/estimates/{id}` (estimate created by the owner), `GET /api/dues`, `GET /api/customers`, recursively assert none of these keys appears: `profit, margin, sheet_cost, sheet_cost_per_kg, scrap_per_kg, scrap_value, material_cost, margin_incl_scrap` — the estimate cases are the ones that must fail before the masking change; (e) assistant 403 and 404 bodies contain no job or estimate data; (f) `GET /docs`, `/redoc`, `/openapi.json` return 404 anonymously; (g) wrong password and unknown username return the same status and the same body; (h) deactivating a user (set `active=False` in the DB) invalidates its existing session (401); (i) a tampered session cookie returns 401; (j) 422 for invalid input (pieces 0, negative price, empty customer name) leaves no order in `GET /api/jobs`.
- [ ] **Step 5: implement the two `api.py` changes** (docs disabled; `mask_estimate`), run the new tests green, then the whole suite. Expected: all previous 57 tests plus the new ones pass, output pristine except the known httpx deprecation warning.
- [ ] **Step 6: Commit** (`git add backend && git commit -m "test+feat: authorization hardening, golden vectors, payment and audit rules"`).

---

### Task 9: Real-server smoke test and README

**Files:**
- Create: `backend/README.md`

**Interfaces:**
- Consumes: the finished app. Produces: a documented way to start the server and a verified login-and-order round trip.

- [ ] **Step 1: Create the first owner and start the server**

```bash
export RINAAZ_SECRET="$(python -c 'import secrets;print(secrets.token_hex(32))')"
mkdir -p "$LOCALAPPDATA/rew-dashboard"          # database must live outside OneDrive (R10)
export RINAAZ_DB="sqlite:///$LOCALAPPDATA/rew-dashboard/rinaaz.db"
python -m rinaaz.cli create-user owner owner      # prompts for a password of 8+ characters
uvicorn rinaaz.main:app --port 8000
```
PowerShell: `$env:RINAAZ_SECRET = python -c "import secrets;print(secrets.token_hex(32))"` and `$env:RINAAZ_DB = 'sqlite:///rinaaz.db'`.

- [ ] **Step 2: Replay the workbook's order row 15 against the running server**

In a second terminal:
```bash
curl -s -c jar -X POST localhost:8000/api/login -H 'content-type: application/json' -d '{"username":"owner","password":"<your password>"}'
curl -s -b jar -X POST localhost:8000/api/jobs -H 'content-type: application/json' -d '{"customer_name":"Test Customer A","order_date":"2026-10-21","width_in":12,"height_in":48,"thickness_mm":2,"pieces":2,"weight_kg":10,"price_per_kg":145,"sheet_cost_per_kg":70,"scrap_per_kg":33,"density":7.9}'
```
Expected JSON contains `"order_no":1`, `"amount_rupees":1450`, `"sheet_weight_kg":11.742944256`, `"profit":685.511062528`, `"status":"DUE"` (the same numbers as Excel `Record` row 15). This exact round trip was run against a live server on 2026-10-21 in the scratch environment.

- [ ] **Step 3: Write `backend/README.md`**

Three short sections: install (`pip install -r requirements.txt`), run tests (`pytest -q`), start the server (Step 1 commands), plus the sentence "Do not commit `*.db` files or `RINAAZ_SECRET`."

- [ ] **Step 4: Delete the test data and commit**

Stop the server, delete `rinaaz.db*` and `jar`, then:
```bash
git add backend/README.md
git commit -m "docs: how to run the backend"
```

---

## Spec coverage (Plan 1)

| Spec requirement | Where |
|---|---|
| Order chain T, L, W, X, Y, Z, AA (02 section 2) | Task 2 `order_figures`; Task 4 `create_job` |
| Estimator F21...G29 (02 section 6) | Task 2 `estimate_figures`; Task 7 `/calc/estimate`, `/estimates` |
| Whole-rupee billing, density 8.2, manual rates, variable loss | Task 2, Task 3 seed, Task 4 |
| Derived PAID/DUE status, partial payments, dues | Task 4 `job_status`, `settle_oldest_first`, `dues` |
| Extra Cutting income | Task 4 `create_extra_cutting` |
| Totals without truncated ranges; weekly profit; monthly income | Task 5 |
| Never-reused order numbers, soft delete, audit trail, date not re-stamped | Task 4 |
| Owner/assistant roles, profit hidden from assistant | Task 7 |
| Data for pages P1-P7 (dashboard, orders, estimator, dues, customers, reports) | Task 7 API |
| UI pages | **Plan 2** |
| Rates & Materials admin screen (density, thickness list) | **Plan 2** (needs endpoints listed below) |
| Audit log viewer, backup/restore, LAN service, print/PDF/Excel export, parallel run | **Plan 3** |

## Deviations from the approved spec (decided while verifying the code)
1. **scrypt (Python standard library) instead of argon2:** no extra dependency on a LAN-only app.
2. **Delete is `POST /jobs/{id}/delete`**, not HTTP DELETE with a body, because many clients drop DELETE bodies.
3. **Reports aggregate in Python**, not SQL, because Decimals are stored as text. Fine for thousands of orders; marked in `reports.py` for revisiting.
4. **No `import_batches`/`import_rows`/`backups` tables:** the owner chose to start fresh; backups are file copies (Plan 3).
5. **Decimals are JSON numbers:** the UI must round for display (amounts are already whole rupees).
6. **Profit uses the rounded billed amount** (`margin = amount_rupees - sheet_cost`). The owner has not said whether profit should be rounded; to use the unrounded amount instead, change one line in `calc.order_figures` and its test.

## Known gaps handed to Plan 2 (small backend additions)
- Owner endpoints to change density and add/remove thickness options.
- Customer detail (orders + balance) and customer merge.
- Audit-log read endpoint (owner only).
- Password change.

## Plans 2 and 3 (to be written after this plan ships)
- **Plan 2 - Frontend:** React + TypeScript + Vite, served by the same FastAPI process. Pages in build order: Login, Order form with live calculation panel (`/calc/order`), Orders list, Payments & Dues, Estimator with "create order from estimate", Customers, Home dashboard, Reports, Rates & Materials. Tests: component tests plus one Playwright flow (login, new order, payment, dues).
- **Plan 3 - Operations:** nightly `VACUUM INTO` backup via Windows Task Scheduler plus a "download backup" button, a restore drill, running the server as a Windows service on the shop PC with a LAN-only firewall rule, print stylesheet and CSV/Excel export, Excel verification by the owner for new densities, a 2-4 week parallel-run checklist against the old workbook.
