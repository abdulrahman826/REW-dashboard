"""Finance routes: owner only (capability finance.view). Every figure is paise; every statement is derived from the same
flows (rinaaz.finance), so the three reports cannot disagree."""
from datetime import date

from fastapi import APIRouter, HTTPException

from rinaaz import finance
from rinaaz.api.deps import DB, FinanceViewer

router = APIRouter()


def _range(start: date, end: date) -> None:
    if end <= start:
        raise HTTPException(422, "the end date must be after the start date")
    if (end - start).days > 366 * 5:
        raise HTTPException(422, "choose a period of at most five years")


@router.get("/finance/statement")
def statement(start: date, end: date, user: FinanceViewer, s: DB):
    """Operating profit statement for [start, end): the lines of spec D.7 with their provisional flags."""
    _range(start, end)
    return finance.statement(s, start, end)


@router.get("/finance/cash-flow")
def cash_flow(start: date, end: date, user: FinanceViewer, s: DB):
    """Cash in and out for [start, end), and the bridge from operating profit to the net cash movement."""
    _range(start, end)
    return finance.cash_flow(s, start, end)


@router.get("/finance/balances")
def balances(user: FinanceViewer, s: DB):
    """What customers owe and hold, what is owed to suppliers and staff, stock and work in progress, as recorded now."""
    return finance.balances(s)
