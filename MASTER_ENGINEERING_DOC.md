# SpendLedger — Master Engineering & Architectural Decisions Document

> **Purpose:** Complete internal reference documenting the specifications, schema design, API contracts, security guarantees, testing architecture, and the engineering **why** behind every decision made while building SpendLedger from scratch.

---

## 1. Product Specification & Scope Boundaries

### Goal
Provide an authenticated personal expense ledger where users define monthly spending caps per category and track real-time spending health (`SAFE`, `WARNING`, `EXCEEDED`).

### Locked MVP User Stories
1. Register, log in, inspect session (`/me`), and log out securely via `HttpOnly` cookies.
2. Create and list monthly category budgets (`YYYY-MM`).
3. Create, filter (by month/category), and delete personal expenses.
4. View a monthly budget summary combining budgeted categories with aggregated expenses (including categories with zero expenses).

### Deliberate Non-Goals (Scope Discipline)
- No Redis, background queues, refresh-token rotation tables, multi-currency conversion, or OAuth—kept strictly focused on mastering core relational modeling, FastAPI layering, security boundaries, integration testing, and same-origin containerization.

---

## 2. System Architecture & File Map

### Layered Backend Separation (Why Routers Never Touch SQL Directly)
```text
HTTP Request
   │
   ▼
api/ (auth.py, ledger.py, deps.py)
   - Parses HTTP cookies, path/query params, and JSON via Pydantic schemas.
   - Translates domain exceptions into HTTP status codes (400, 401, 404, 409).
   - Never contains raw SQL or business math.
   │
   ▼
services/ (auth_service.py, ledger_service.py)
   - Enforces domain rules and runs parameterized Async SQLAlchemy queries.
   - Raises plain Python domain exceptions (EmailTakenError, DuplicateBudgetError, etc.).
   - Completely decoupled from HTTP/FastAPI.
   │
   ▼
models.py + db.py + PostgreSQL 16
   - Persistent schema with DB-level constraints (PK, FK, UNIQUE, CHECK, Indexes).

```

### Repository Tree

```text
spendledger/
├── Dockerfile                  # Multi-stage build (Node 22 -> Python 3.12-slim)
├── docker-compose.yml          # Postgres 16 (named volume + healthcheck) + App
├── .env.example                # Safe environment variable template
├── .gitignore / .dockerignore  # Secret, venv, cache, and node_modules exclusions
├── README.md
├── MASTER_ENGINEERING_DOC.md
├── backend/
│   ├── requirements.txt
│   ├── alembic.ini
│   ├── pytest.ini
│   ├── alembic/
│   │   ├── env.py              # Async Alembic wired to settings.database_url & Base.metadata
│   │   └── versions/           # Versioned schema migrations
│   ├── app/
│   │   ├── config.py           # pydantic-settings environment configuration
│   │   ├── db.py               # AsyncEngine, SessionLocal, Base, get_db() yield dependency
│   │   ├── models.py           # SQLAlchemy ORM tables & constraints
│   │   ├── schemas.py          # Pydantic v2 request/response DTOs
│   │   ├── security.py         # Argon2 (via to_thread) + PyJWT HS256 helpers
│   │   ├── main.py             # FastAPI app, routers, /healthz, SPA static serving
│   │   ├── services/
│   │   │   ├── auth_service.py
│   │   │   └── ledger_service.py
│   │   └── api/
│   │       ├── deps.py         # get_current_user cookie auth dependency
│   │       ├── auth.py
│   │       └── ledger.py
│   └── tests/
│       ├── conftest.py         # Real Postgres test DB override + TRUNCATE fixture
│       └── test_api.py         # 8 end-to-end integration & defense-in-depth tests
└── frontend/
    ├── vite.config.ts          # Dev proxy (/api, /healthz -> :8000)
    └── src/
        ├── api.ts              # Typed fetch wrapper with credentials: "include"
        ├── App.tsx             # Auth + Monthly Budget Guard + Expense dashboard
        └── index.css

```

---

## 3. Database Schema & Core SQL Decisions

### Tables (Managed Exclusively by Alembic)

1. **`users`**
* `id UUID PRIMARY KEY DEFAULT gen_random_uuid()`
* `email VARCHAR(255) NOT NULL UNIQUE`
* `password_hash VARCHAR(255) NOT NULL`
* `created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()`
* Constraint: `ck_users_email_lowercase CHECK (email = LOWER(email))`


2. **`budgets`**
* `id UUID PRIMARY KEY DEFAULT gen_random_uuid()`
* `user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE`
* `category VARCHAR(50) NOT NULL`
* `month VARCHAR(7) NOT NULL` (`YYYY-MM`)
* `limit_amount NUMERIC(10, 2) NOT NULL`
* Constraints: `ck_budgets_limit_positive CHECK (limit_amount > 0)`, `uq_budgets_user_cat_month UNIQUE (user_id, category, month)`


3. **`expenses`**
* `id UUID PRIMARY KEY DEFAULT gen_random_uuid()`
* `user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE`
* `title VARCHAR(120) NOT NULL`
* `category VARCHAR(50) NOT NULL`
* `amount NUMERIC(10, 2) NOT NULL`
* `spent_on DATE NOT NULL`
* `created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()`
* Constraint: `ck_expenses_amount_positive CHECK (amount > 0)`
* Index: `ix_expenses_user_date (user_id, spent_on)`



### Strong Engineering Decisions & Why

| Decision | Alternative Rejected | Why We Chose This |
| --- | --- | --- |
| **`NUMERIC(10, 2)` + Python `Decimal`** | `FLOAT` / Python `float` | Binary floating-point math causes precision drift (`0.1 + 0.2 != 0.3`). Financial values require exact base-10 arithmetic end-to-end. |
| **UUID Primary Keys (`gen_random_uuid()`)** | Auto-increment `SERIAL` integers | Prevents trivial enumeration (`DELETE /expenses/1, 2, 3...`) and avoids leaking user/record counts. |
| **DB-level `CHECK` & `UNIQUE` constraints** | Python-only validation | Defense in depth. Even if an API bug, migration script, or concurrent race slips past Python, PostgreSQL physically blocks negative money, uppercase duplicate emails, and duplicate monthly budgets. |
| **Catch `IntegrityError` on `INSERT`** | `SELECT` existence check before `INSERT` | A read-then-write check has a TOCTOU race condition under concurrent requests. Relying on the `UNIQUE` index + catching `IntegrityError` is atomic and race-safe. |
| **Half-open date range (`>= start AND < next_month`)** | `TO_CHAR(spent_on, 'YYYY-MM') = :month` | Wrapping an indexed column in a function disables B-Tree index usage (forcing a full table scan). Half-open range predicates hit `ix_expenses_user_date` directly. |
| **`LEFT JOIN` with date filter inside `ON`** | `INNER JOIN`, or putting `e.spent_on` in `WHERE` | `LEFT JOIN` preserves budgeted categories with zero expenses. Putting `e.spent_on` in `WHERE` filters out `NULL` right-side rows and silently degrades `LEFT JOIN` into `INNER JOIN`. |
| **`COALESCE(SUM(e.amount), 0.00)`** | Raw `SUM(e.amount)` | In SQL, `limit_amount - NULL` evaluates to `NULL`, not `limit_amount`. `COALESCE` converts unmatched `NULL` sums into exact `0.00`. |
| **`TIMESTAMPTZ` everywhere** | Naive `TIMESTAMP` | Guarantees consistent UTC storage regardless of server or developer machine timezone. |
| **Alembic async template (`-t async`)** | Manual `.sql` files or `create_all()` in prod | `create_all()` cannot alter existing tables safely. Alembic provides versioned, repeatable migrations tracked in `alembic_version`. |

---

## 4. API Contract (11 Endpoints)

| Method | Endpoint | Auth | Success | Error Codes & Rules |
| --- | --- | --- | --- | --- |
| `GET` | `/healthz` | Public | `200` | Runs `SELECT 1` to prove live DB connectivity. |
| `POST` | `/api/v1/auth/register` | Public | `201` | Normalizes email lowercase; sets `HttpOnly` cookie; `409` on duplicate email; `422` on invalid email or password < 8 chars. |
| `POST` | `/api/v1/auth/login` | Public | `200` | Verifies Argon2 hash; sets `HttpOnly` cookie; `401` on bad email or password (same message to avoid leaking account existence). |
| `POST` | `/api/v1/auth/logout` | Public | `204` | Clears `access_token` cookie (`path="/"`). |
| `GET` | `/api/v1/auth/me` | Cookie | `200` | Returns `UserResponse` (`id`, `email`, `created_at` — never `password_hash`); `401` if missing/invalid/expired. |
| `POST` | `/api/v1/budgets` | Cookie | `201` | `400` on impossible calendar month (e.g. `2026-13`); `409` on duplicate `(user, category, month)`; `422` on non-positive limit or bad format. |
| `GET` | `/api/v1/budgets` | Cookie | `200` | Optional `?month=YYYY-MM`; scoped strictly to `current_user.id`. |
| `POST` | `/api/v1/expenses` | Cookie | `201` | `422` on amount `<= 0` or invalid date. |
| `GET` | `/api/v1/expenses` | Cookie | `200` | Optional `?month=YYYY-MM` and `?category=...`; sorted newest first. |
| `DELETE` | `/api/v1/expenses/{id}` | Cookie | `204` | Atomic `DELETE ... WHERE id = :id AND user_id = :uid RETURNING id`. Returns `404` if missing OR owned by another user. |
| `GET` | `/api/v1/summary` | Cookie | `200` | Required `?month=YYYY-MM`. Status thresholds: `EXCEEDED` (`spent > limit`), `WARNING` (`spent >= 80%`), else `SAFE`. |

---

## 5. Security, Async & Infrastructure Decisions

1. **Argon2 Offloaded via `asyncio.to_thread()`:** Password hashing is deliberately CPU-intensive. Calling it synchronously inside an `async def` route freezes FastAPI's entire event loop for all concurrent users. Offloading it to a worker thread keeps the server responsive.
2. **`HttpOnly; SameSite=Lax` Cookie over `localStorage`:** Tokens in `localStorage` can be stolen by any XSS script. `HttpOnly` makes the JWT invisible to JavaScript; `SameSite=Lax` mitigates cross-site CSRF; `COOKIE_SECURE` toggles HTTPS-only in production.
3. **Separate `models.py` vs. `schemas.py`:** Prevents accidental secret leaks (like exposing `password_hash`) and decouples API JSON contracts from database table internals.
4. **`expire_on_commit=False` on `async_sessionmaker`:** Prevents SQLAlchemy from expiring ORM attributes after `commit()`, which would otherwise trigger an implicit synchronous lazy-load and crash inside async code.
5. **Same-Origin Architecture (Dev & Prod):** Dev uses Vite's proxy (`/api` → `:8000`); Prod uses a multi-stage Docker build where FastAPI serves `frontend/dist` and `/api/v1/*` on one origin (`:8000`). Result: zero CORS misconfiguration and reliable `SameSite=Lax` cookies.
6. **SPA Path-Traversal & API 404 Guard (`main.py`):** The catch-all SPA handler explicitly returns `404` for unknown `/api/*` paths (never serving `index.html` for broken API routes) and verifies `FRONTEND_DIST.resolve() in candidate.parents` before serving static files.
7. **Docker Compose Named Volume + `pg_isready` Healthcheck:** Named volume `pgdata` persists Postgres data across container restarts; `depends_on: condition: service_healthy` prevents the app container from running `alembic upgrade head` before PostgreSQL finishes booting.

---

## 6. Testing Strategy (8 Automated Integration Tests)

* **Real PostgreSQL (`spendledger_test`), never SQLite:** Guarantees UUID defaults, `NUMERIC` precision, and `CHECK`/`UNIQUE` constraints behave identically to production.
* **FastAPI `dependency_overrides[get_db]` + `NullPool`:** Swaps the DB session cleanly without modifying app code and avoids async connection-pool loop conflicts on Windows.
* **Per-Test Isolation:** `autouse=True` fixture runs `TRUNCATE TABLE expenses, budgets, users CASCADE` before every test.
* **Verified Coverage (`backend/tests/test_api.py`):**
1. `test_healthz` — live DB connectivity.
2. `test_auth_lifecycle_and_duplicate_email` — `401`, lowercase normalization, no `password_hash` leak, `409`, cookie `/me`, logout `204`, login `401`/`200`.
3. `test_duplicate_budget_returns_409` — DB `UNIQUE` constraint translated to HTTP `409`.
4. `test_validation_rejects_bad_inputs` — Pydantic `422` vs. calendar month `400`.
5. `test_monthly_summary_safe_warning_exceeded` — month boundary isolation, `LEFT JOIN` zero-spend category preservation, `SAFE` / `WARNING` / `EXCEEDED` transitions.
6. `test_delete_expense_and_second_delete_404` — delete `204` and idempotent missing `404`.
7. `test_idor_isolation_between_two_users` — Bob cannot view or delete Alice's expense (`404`).
8. `test_db_check_constraint_enforced_directly` — raw SQLAlchemy insert of `-50` raises `IntegrityError`, proving DB-level defense even if API validation is bypassed.



---

## 7. Quick Interview Defense Prompts (60-Second Answers)

* **Why FastAPI?** Native `async/await` for non-blocking I/O, automatic Pydantic request/response validation, clean dependency injection (`Depends(get_db)`, `Depends(get_current_user)`), and instant OpenAPI/Swagger docs.
* **Why PostgreSQL over NoSQL?** Financial budgets and expenses are strictly relational and require ACID guarantees, exact `NUMERIC` arithmetic, foreign keys, `CHECK`/`UNIQUE` constraints, and relational `LEFT JOIN`/`GROUP BY` aggregations.
* **How do frontend and backend communicate?** Same-origin delivery—Vite proxies `/api` in dev, and FastAPI serves the built React bundle in production—using `fetch(..., { credentials: "include" })` so `HttpOnly` JWT cookies travel automatically without CORS workarounds.
* **How did you prevent one user from deleting another user's data?** Every query filters by `current_user.id` extracted from the verified JWT cookie, and deletes execute atomically with `WHERE id = :id AND user_id = :uid`, returning `404` on zero affected rows to prevent ID enumeration.

```

---

## Close Out `SpendLedger` (2 Minutes)

Save both files, then run these 3 commands from `D:\soorya\job_mastery\spendledger`:

```powershell
git add .
git status   # verify NO .venv/, NO backend/.env, NO frontend/node_modules/ appear!
git commit -m "Build full-stack SpendLedger with FastAPI, PostgreSQL, Alembic, Pytest, React, and Docker"
docker compose down

```