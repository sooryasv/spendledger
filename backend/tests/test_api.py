import datetime

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.main import app
from app.models import Expense, User


async def _register(client: AsyncClient, email: str, password: str = "password123") -> dict:
    res = await client.post("/api/v1/auth/register", json={"email": email, "password": password})
    assert res.status_code == 201
    return res.json()


async def test_healthz(client: AsyncClient) -> None:
    res = await client.get("/healthz")
    assert res.status_code == 200
    assert res.json() == {"status": "ok", "db": 1}


async def test_auth_lifecycle_and_duplicate_email(client: AsyncClient) -> None:
    # Unauthenticated request blocked
    assert (await client.get("/api/v1/auth/me")).status_code == 401

    # Register normalizes email and never leaks password_hash
    res = await client.post(
        "/api/v1/auth/register",
        json={"email": "Soorya@Test.com", "password": "password123"},
    )
    assert res.status_code == 201
    body = res.json()
    assert body["email"] == "soorya@test.com"
    assert "password_hash" not in body

    # Duplicate email returns 409 Conflict
    dup = await client.post(
        "/api/v1/auth/register",
        json={"email": "soorya@test.com", "password": "password123"},
    )
    assert dup.status_code == 409

    # Cookie unlocks /me
    me = await client.get("/api/v1/auth/me")
    assert me.status_code == 200
    assert me.json()["email"] == "soorya@test.com"

    # Logout clears cookie
    assert (await client.post("/api/v1/auth/logout")).status_code == 204
    assert (await client.get("/api/v1/auth/me")).status_code == 401

    # Wrong password rejected; right password succeeds
    bad = await client.post(
        "/api/v1/auth/login",
        json={"email": "soorya@test.com", "password": "wrongpassword"},
    )
    assert bad.status_code == 401
    ok = await client.post(
        "/api/v1/auth/login",
        json={"email": "soorya@test.com", "password": "password123"},
    )
    assert ok.status_code == 200


async def test_duplicate_budget_returns_409(client: AsyncClient) -> None:
    await _register(client, "user1@test.com")
    payload = {"category": "Food", "month": "2026-12", "limit_amount": "250.00"}

    assert (await client.post("/api/v1/budgets", json=payload)).status_code == 201
    assert (await client.post("/api/v1/budgets", json=payload)).status_code == 409


async def test_validation_rejects_bad_inputs(client: AsyncClient) -> None:
    # Short password -> 422
    bad_pw = await client.post(
        "/api/v1/auth/register", json={"email": "val@test.com", "password": "123"}
    )
    assert bad_pw.status_code == 422

    await _register(client, "val@test.com")

    # Negative expense -> 422
    neg = await client.post(
        "/api/v1/expenses",
        json={"title": "Bad", "category": "Food", "amount": "-10.00", "spent_on": "2026-12-10"},
    )
    assert neg.status_code == 422

    # Bad month format -> 422; impossible calendar month -> 400
    assert (await client.get("/api/v1/summary?month=dec-2026")).status_code == 422
    assert (await client.get("/api/v1/summary?month=2026-13")).status_code == 400


async def test_monthly_summary_safe_warning_exceeded(client: AsyncClient) -> None:
    await _register(client, "summary@test.com")
    await client.post(
        "/api/v1/budgets", json={"category": "Food", "month": "2026-12", "limit_amount": "250.00"}
    )
    await client.post(
        "/api/v1/budgets", json={"category": "Travel", "month": "2026-12", "limit_amount": "500.00"}
    )

    # Expense from another month must NOT leak into 2026-12
    await client.post(
        "/api/v1/expenses",
        json={"title": "Nov Meal", "category": "Food", "amount": "200.00", "spent_on": "2026-11-28"},
    )
    # 210 / 250 = 84% -> WARNING; Travel has 0 spend -> SAFE via LEFT JOIN
    await client.post(
        "/api/v1/expenses",
        json={"title": "Lunch", "category": "Food", "amount": "120.00", "spent_on": "2026-12-10"},
    )
    await client.post(
        "/api/v1/expenses",
        json={"title": "Dinner", "category": "Food", "amount": "90.00", "spent_on": "2026-12-12"},
    )

    res = await client.get("/api/v1/summary?month=2026-12")
    assert res.status_code == 200
    assert res.json() == [
        {
            "category": "Food",
            "limit_amount": "250.00",
            "spent": "210.00",
            "remaining": "40.00",
            "status": "WARNING",
        },
        {
            "category": "Travel",
            "limit_amount": "500.00",
            "spent": "0.00",
            "remaining": "500.00",
            "status": "SAFE",
        },
    ]

    # Push Food over 250 -> EXCEEDED
    await client.post(
        "/api/v1/expenses",
        json={"title": "Snacks", "category": "Food", "amount": "50.00", "spent_on": "2026-12-15"},
    )
    res2 = await client.get("/api/v1/summary?month=2026-12")
    food = res2.json()[0]
    assert food["spent"] == "260.00"
    assert food["remaining"] == "-10.00"
    assert food["status"] == "EXCEEDED"


async def test_delete_expense_and_second_delete_404(client: AsyncClient) -> None:
    await _register(client, "del@test.com")
    created = await client.post(
        "/api/v1/expenses",
        json={"title": "Coffee", "category": "Food", "amount": "60.00", "spent_on": "2026-12-10"},
    )
    expense_id = created.json()["id"]

    assert (await client.delete(f"/api/v1/expenses/{expense_id}")).status_code == 204
    assert (await client.delete(f"/api/v1/expenses/{expense_id}")).status_code == 404


async def test_idor_isolation_between_two_users() -> None:
    transport = ASGITransport(app=app)
    async with (
        AsyncClient(transport=transport, base_url="http://test") as client_a,
        AsyncClient(transport=transport, base_url="http://test") as client_b,
    ):
        await _register(client_a, "alice@test.com")
        await _register(client_b, "bob@test.com")

        exp = await client_a.post(
            "/api/v1/expenses",
            json={"title": "Alice Lunch", "category": "Food", "amount": "150.00", "spent_on": "2026-12-10"},
        )
        alice_expense_id = exp.json()["id"]

        # Bob cannot see or delete Alice's expense (404 prevents ID enumeration)
        assert (await client_b.get("/api/v1/expenses")).json() == []
        assert (await client_b.delete(f"/api/v1/expenses/{alice_expense_id}")).status_code == 404

        # Alice's expense is still untouched
        assert len((await client_a.get("/api/v1/expenses")).json()) == 1


async def test_db_check_constraint_enforced_directly(db_session: AsyncSession) -> None:
    """Defense-in-depth proof: PostgreSQL blocks negative amounts even if API validation is bypassed."""
    user = User(email="rawdb@test.com", password_hash="fake_hash")
    db_session.add(user)
    await db_session.flush()

    bad_expense = Expense(
        user_id=user.id,
        title="Bypassed",
        category="Food",
        amount=-50,
        spent_on=datetime.date(2026, 12, 10),
    )
    db_session.add(bad_expense)
    with pytest.raises(IntegrityError):
        await db_session.commit()
    await db_session.rollback()