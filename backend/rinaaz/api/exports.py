"""Excel exports (owner only: they carry margin, sheet cost and the whole ledger). Same filters as the JSON lists, no paging."""
from datetime import date

from fastapi import APIRouter, Response

from rinaaz import customers as cust
from rinaaz import exports as xl
from rinaaz import payments as pay
from rinaaz import reports as reports_svc
from rinaaz import services as svc
from rinaaz.api.deps import DB, Owner, guarded
from rinaaz.api.serializers import job_out, payments_out

router = APIRouter()
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def _file(content: bytes, name: str) -> Response:
    """`name` is ASCII by construction (fixed words plus xl.safe_filename_part)."""
    return Response(content, media_type=XLSX, headers={
        "Content-Disposition": f'attachment; filename="{name}-{date.today():%Y%m%d}.xlsx"',
        "Cache-Control": "no-store"})


@router.get("/export/orders.xlsx")
def export_orders(user: Owner, s: DB, q: str | None = None, status: str | None = None, start: date | None = None,
                  end: date | None = None, customer_id: int | None = None, kind: str | None = None,
                  rates_source: str | None = None, lifecycle: str | None = None, sort: str = "order_date",
                  order: str = "desc"):
    rows, _ = guarded(lambda: svc.list_jobs(
        s, q=q, status=status, start=start, end=end, customer_id=customer_id, kind=kind, rates_source=rates_source,
        lifecycle=lifecycle, sort=sort, order=order, limit=None))
    return _file(xl.orders_xlsx([job_out(s, j, user, paid, name) for j, name, paid in rows]), "orders")


@router.get("/export/dues.xlsx")
def export_dues(user: Owner, s: DB):
    return _file(xl.dues_xlsx(pay.dues(s, limit=None)), "dues")


@router.get("/export/payments.xlsx")
def export_payments(user: Owner, s: DB, customer_id: int | None = None, job_id: int | None = None,
                    start: date | None = None, end: date | None = None, include_voided: bool = False):
    rows, _ = pay.list_payments(s, customer_id=customer_id, job_id=job_id, start=start, end=end,
                                include_voided=include_voided, limit=None)
    return _file(xl.payments_xlsx(payments_out(s, rows)), "payments")


@router.get("/export/report.xlsx")
def export_report(user: Owner, s: DB, start: date, end: date, granularity: str):
    series = guarded(lambda: reports_svc.series(s, start, end, granularity))     # validates the range first
    return _file(xl.report_xlsx(reports_svc.summary(s, start, end), series, start, end), "report")


@router.get("/export/customer/{customer_id}.xlsx")
def export_customer(customer_id: int, user: Owner, s: DB):
    c = guarded(lambda: cust.get_customer(s, customer_id))
    rows, _ = svc.list_jobs(s, customer_id=c.id, sort="order_date", order="asc", limit=None)
    payments, _ = pay.list_payments(s, customer_id=c.id, include_voided=True, limit=None)
    content = xl.statement_xlsx(
        {"name": c.name, "phone": c.phone, "place": c.place}, pay.customer_balance(s, c.id),
        [job_out(s, j, user, paid, name) for j, name, paid in rows], payments_out(s, payments[::-1]), date.today())
    return _file(content, f"statement-{xl.safe_filename_part(c.name)}")
