import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.db import get_db
from app.models import Budget, Expense, User
from app.schemas import (
    BudgetCreate,
    BudgetResponse,
    BudgetSummaryItem,
    ExpenseCreate,
    ExpenseResponse,
)
from app.services.ledger_service import (
    DuplicateBudgetError,
    ExpenseNotFoundError,
    InvalidMonthError,
    create_budget,
    create_expense,
    delete_expense,
    get_monthly_summary,
    list_budgets,
    list_expenses,
)

router = APIRouter(prefix="/api/v1", tags=["ledger"])
MONTH_PATTERN = r"^\d{4}-\d{2}$"


@router.post("/budgets", response_model=BudgetResponse, status_code=status.HTTP_201_CREATED)
async def add_budget(
    payload: BudgetCreate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Budget:
    try:
        return await create_budget(db, current_user.id, payload)
    except InvalidMonthError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    except DuplicateBudgetError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc


@router.get("/budgets", response_model=list[BudgetResponse])
async def get_budgets(
    month: str | None = Query(default=None, pattern=MONTH_PATTERN),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[Budget]:
    try:
        return await list_budgets(db, current_user.id, month=month)
    except InvalidMonthError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.post("/expenses", response_model=ExpenseResponse, status_code=status.HTTP_201_CREATED)
async def add_expense(
    payload: ExpenseCreate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Expense:
    return await create_expense(db, current_user.id, payload)


@router.get("/expenses", response_model=list[ExpenseResponse])
async def get_expenses(
    month: str | None = Query(default=None, pattern=MONTH_PATTERN),
    category: str | None = Query(default=None, min_length=1, max_length=50),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[Expense]:
    try:
        return await list_expenses(db, current_user.id, month=month, category=category)
    except InvalidMonthError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.delete("/expenses/{expense_id}", status_code=status.HTTP_204_NO_CONTENT)
async def remove_expense(
    expense_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> None:
    try:
        await delete_expense(db, current_user.id, expense_id)
    except ExpenseNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@router.get("/summary", response_model=list[BudgetSummaryItem])
async def monthly_summary(
    month: str = Query(pattern=MONTH_PATTERN),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[BudgetSummaryItem]:
    try:
        return await get_monthly_summary(db, current_user.id, month)
    except InvalidMonthError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc