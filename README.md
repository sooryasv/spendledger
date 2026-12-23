# SpendLedger

A full-stack personal expense tracker and monthly category budget guard built with **FastAPI**, **Async SQLAlchemy**, **PostgreSQL 16**, **Alembic**, **React (TypeScript)**, and **Docker**.

## Core Features
- **Session Authentication:** Email/password registration and login using **Argon2** password hashing (offloaded via `asyncio.to_thread`) and **JWT stored in `HttpOnly; SameSite=Lax` cookies**.
- **Monthly Budget Guard:** Per-category monthly caps (`UNIQUE (user_id, category, month)`) with live `SAFE`, `WARNING` (≥ 80%), and `EXCEEDED` (> 100%) status via PostgreSQL `LEFT JOIN` + `COALESCE`.
- **Multi-User Isolation:** Every query is scoped to `current_user.id`; cross-user delete attempts return `404` to prevent resource ID enumeration.
- **Database-Enforced Integrity:** Exact decimal money storage (`NUMERIC(10, 2)`), lowercase email `CHECK` constraint, positive amount `CHECK` constraints, composite B-Tree date index, and Alembic migrations.
- **Same-Origin Delivery:** Multi-stage Docker build compiles the React frontend and serves both static assets and `/api/v1/*` from one FastAPI origin on port `8000`.

## API Overview
| Method | Endpoint | Auth | Purpose |
| :--- | :--- | :--- | :--- |
| `GET` | `/healthz` | Public | Live PostgreSQL connectivity check (`SELECT 1`) |
| `POST` | `/api/v1/auth/register` / `login` | Public | Create account or sign in (sets `HttpOnly` JWT cookie) |
| `GET` | `/api/v1/auth/me` | Cookie | Fetch current authenticated user |
| `POST` | `/api/v1/auth/logout` | Public | Clear session cookie |
| `POST` / `GET` | `/api/v1/budgets` | Cookie | Create (`409` on duplicate) or list monthly category budgets |
| `POST` / `GET` | `/api/v1/expenses` | Cookie | Record or filter personal expenses by month/category |
| `DELETE` | `/api/v1/expenses/{id}` | Cookie | Atomically delete own expense (`404` if missing or another user's) |
| `GET` | `/api/v1/summary?month=YYYY-MM` | Cookie | Monthly limit vs. spend vs. remaining status report |

## Quick Start (Docker — Recommended)
```bash
docker compose up --build -d
```
- **App UI:** `http://localhost:8000`
- **API Docs (Swagger):** `http://localhost:8000/docs`
- **Health Check:** `http://localhost:8000/healthz`

## Local Development (Hot Reload)
1. Start PostgreSQL:
   ```bash
   docker compose up -d db
   ```
2. Run backend (`backend/`):
   ```bash
   cp ../.env.example .env
   python -m venv .venv
   # Activate .venv (Windows: .\.venv\Scripts\Activate.ps1 | Linux/macOS: source .venv/bin/activate)
   python -m pip install -r requirements.txt
   python -m alembic upgrade head
   uvicorn app.main:app --reload
   ```
3. Run frontend (`frontend/`):
   ```bash
   npm install
   npm run dev
   ```
   Open `http://localhost:5173` (Vite proxies `/api` and `/healthz` to `[http://127.0.0.1:8000](http://127.0.0.1:8000)`).

## Automated Tests (Real PostgreSQL)
Create the dedicated test database once, then run Pytest:
```bash
docker compose exec db psql -U spend -d spendledger -c "CREATE DATABASE spendledger_test;"
cd backend
python -m pytest -v
```