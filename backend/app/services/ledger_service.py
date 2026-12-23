import uuid
from datetime import date
from decimal import Decimal
from typing import Literal

from sqlalchemy import and_, delete, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Budget, Expense
from app.schemas import BudgetCreate, BudgetSummaryItem, ExpenseCreate


class DuplicateBudgetError(Exception):
    pass


class ExpenseNotFoundError(Exception):
    pass


class InvalidMonthError(Exception):
    pass


def parse_month_range(month: str) -> tuple[date, date]:
    """Convert 'YYYY-MM' into a half-open [start, next_month) date range."""
    try:
        year_str, mon_str = month.split("-")
        year, mon = int(year_str), int(mon_str)
        start_date = date(year, mon, 1)
    except ValueError as exc:
        raise InvalidMonthError("Month must be a valid YYYY-MM value") from exc
    end_date = date(year + 1, 1, 1) if mon == 12 else date(year, mon + 1, 1)
    return start_date, end_date


async def create_budget(
    db: AsyncSession, user_id: uuid.UUID, payload: BudgetCreate
) -> Budget:
    parse_month_range(payload.month)
    budget = Budget(
        user_id=user_id,
        category=payload.category.strip(),
        month=payload.month,
        limit_amount=payload.limit_amount,
    )
    db.add(budget)
    try:
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        raise DuplicateBudgetError(
            f"Budget already exists for {budget.category} in {budget.month}"
        ) from exc
    await db.refresh(budget)
    return budget


async def list_budgets(
    db: AsyncSession, user_id: uuid.UUID, month: str | None = None
) -> list[Budget]:
    stmt = select(Budget).where(Budget.user_id == user_id)
    if month is not None:
        parse_month_range(month)
        stmt = stmt.where(Budget.month == month)
    stmt = stmt.order_by(Budget.month.desc(), Budget.category.asc())
    return list((await db.scalars(stmt)).all())


async def create_expense(
    db: AsyncSession, user_id: uuid.UUID, payload: ExpenseCreate
) -> Expense:
    expense = Expense(
        user_id=user_id,
        title=payload.title.strip(),
        category=payload.category.strip(),
        amount=payload.amount,
        spent_on=payload.spent_on,
    )
    db.add(expense)
    await db.commit()
    await db.refresh(expense)
    return expense


async def list_expenses(
    db: AsyncSession,
    user_id: uuid.UUID,
    month: str | None = None,
    category: str | None = None,
) -> list[Expense]:
    stmt = select(Expense).where(Expense.user_id == user_id)
    if month is not None:
        start_date, end_date = parse_month_range(month)
        stmt = stmt.where(Expense.spent_on >= start_date, Expense.spent_on < end_date)
    if category is not None:
        stmt = stmt.where(Expense.category == category.strip())
    stmt = stmt.order_by(Expense.spent_on.desc(), Expense.created_at.desc())
    return list((await db.scalars(stmt)).all())


async def delete_expense(
    db: AsyncSession, user_id: uuid.UUID, expense_id: uuid.UUID
) -> None:
    result = await db.execute(
        delete(Expense)
        .where(Expense.id == expense_id, Expense.user_id == user_id)
        .returning(Expense.id)
    )
    if result.scalar_one_or_none() is None:
        raise ExpenseNotFoundError("Expense not found")
    await db.commit()


async def get_monthly_summary(
    db: AsyncSession, user_id: uuid.UUID, month: str
) -> list[BudgetSummaryItem]:
    start_date, end_date = parse_month_range(month)
    spent_expr = func.coalesce(func.sum(Expense.amount), Decimal("0.00"))
    stmt = (
        select(
            Budget.category,
            Budget.limit_amount,
            spent_expr.label("spent"),
        )
        .outerjoin(
            Expense,
            and_(
                Expense.user_id == Budget.user_id,
                Expense.category == Budget.category,
                Expense.spent_on >= start_date,
                Expense.spent_on < end_date,
            ),
        )
        .where(Budget.user_id == user_id, Budget.month == month)
        .group_by(Budget.id, Budget.category, Budget.limit_amount)
        .order_by(Budget.category.asc())
    )
    rows = (await db.execute(stmt)).all()
    items: list[BudgetSummaryItem] = []
    for row in rows:
        spent = Decimal(row.spent)
        remaining = row.limit_amount - spent
        if spent > row.limit_amount:
            status_label: Literal["SAFE", "WARNING", "EXCEEDED"] = "EXCEEDED"
        elif spent >= row.limit_amount * Decimal("0.80"):
            status_label = "WARNING"
        else:
            status_label = "SAFE"
        items.append(
            BudgetSummaryItem(
                category=row.category,
                limit_amount=row.limit_amount,
                spent=spent,
                remaining=remaining,
                status=status_label,
            )
        )
    return items