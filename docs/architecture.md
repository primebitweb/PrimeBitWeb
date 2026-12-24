# Architecture

Status: Phase 2. Sections marked *planned* do not exist in code yet.

## Overview

```
Browser ──► Next.js (apps/web, :3000) ──HTTP/JSON──► FastAPI (apps/api, :8000) ──► PostgreSQL (:5432)
                                                         │
                                                         └──► AI providers via LangGraph   (planned, Phase 6+)
```

- The frontend talks to the backend only through the REST API under `/api/v1`.
- The backend is the only component with database access and, later, the only one holding AI-provider keys.
- Claude Desktop is a development assistant, not part of the running system.

## Backend (`apps/api`)

| Module | Responsibility |
|---|---|
| `app/main.py` | `create_app()` factory: CORS, request logging, JSON error handler, routers |
| `app/core/config.py` | Settings from environment variables and the root `.env` (pydantic-settings) |
| `app/core/logging.py` | Log format; middleware that logs every request with duration and an `X-Request-ID` |
| `app/core/database.py` | SQLAlchemy engine (psycopg 3), session factory, connection check |
| `app/api/v1/router.py` | Mounts all v1 routes |
| `app/api/v1/health.py` | `GET /api/v1/health` |
| `app/api/v1/system.py` | `GET /api/v1/system/overview` (schema revision, row counts) |
| `app/models/` | SQLAlchemy models: `identity` (users, roles, permissions), `organization` (departments, agents), `activity` (audit logs, notifications) |
| `app/db/init.py`, `app/db/seed.py` | Create database, run migrations, seed; `--status`, `--sql` |

Decisions:

- **Sync SQLAlchemy with psycopg 3.** One driver for the app and Alembic, Windows wheels for Python 3.11–3.13, no compiler needed. FastAPI runs sync DB work in its thread pool.
- **API starts without a database.** Health reports `status: degraded` and `database: unavailable` with only the error type — never the URL or password.
- **Explicit CORS origins.** `*` cannot be combined with credentials (needed for auth in Phase 3).
- **Errors never leak internals.** Unhandled exceptions return `{"error": {"code": "internal_error", "request_id": ...}}`; details go to the log with the same request id.
- **No placeholder endpoints.** Routes appear only with real storage and tests.

### API (implemented)

| Method | Path | Description |
|---|---|---|
| GET | `/` | Service name, version and links |
| GET | `/api/v1/health` | `{status, service, version, environment, database: {status, error}, time}` |
| GET | `/api/v1/system/overview` | `{schema_revision, schema_head, schema_up_to_date, counts}`; 503 if the database is down. Public until Phase 3 |
| GET | `/api/docs` | Swagger UI |

## Frontend (`apps/web`)

| Folder | Content |
|---|---|
| `app/` | App Router pages and layout |
| `components/` | UI components (`backend-status.tsx`) |
| `hooks/` | Client hooks (`use-health.ts`) |
| `lib/` | API client with timeout and typed errors (`api.ts`), public config (`config.ts`) |

The API address comes from `NEXT_PUBLIC_API_URL` (default `http://localhost:8000`), inlined at build time.

## Database (`database/`)

See [database.md](database.md). Integrity rules live in PostgreSQL itself (check constraints, foreign keys with RESTRICT/CASCADE/SET NULL, triggers for `updated_at` and the append-only audit log), so they hold even for writes that bypass the API. Pooled connections are closed on API shutdown.

## Planned

| Phase | Adds |
|---|---|
| 3 | authentication, password hashing, RBAC, protected routes |
| 4 | dashboard layout, Arabic/RTL + English/LTR, dark/light themes |
| 6+ | AI provider abstraction, agents, LangGraph workflows, approvals, global stop |
