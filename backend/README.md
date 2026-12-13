# Backend (`backend/`)

Python + FastAPI backend service for **RootCause AI**, organized as a layered, modular architecture with Neon PostgreSQL (SQLAlchemy + Alembic) planned for upcoming milestones.

## Architecture & Folder Structure

```text
backend/
├── app/
│   ├── __init__.py
│   ├── main.py             # FastAPI app factory & central router registration only
│   ├── api/
│   │   ├── __init__.py
│   │   ├── health.py       # Liveness (GET /health) & readiness (GET /ready) endpoints
│   │   ├── router.py       # Central API router (system, health, and /api/v1)
│   │   ├── system.py       # System-level endpoints (GET /)
│   │   └── v1/
│   │       ├── __init__.py
│   │       └── router.py   # Version 1 API router registry for feature modules
│   ├── core/
│   │   ├── __init__.py
│   │   ├── config.py       # Pydantic Settings configuration & validation
│   │   ├── exceptions.py   # AppException hierarchy & centralized error handlers
│   │   ├── logging.py      # Logging setup, correlation ID filter & secret redaction
│   │   └── middleware.py   # Request correlation ID & safe access logging middleware
│   ├── db/
│   │   ├── __init__.py
│   │   ├── engine.py       # Synchronous SQLAlchemy 2.x + Psycopg 3 engine & SELECT 1 check
│   │   └── session.py      # Session factory, FastAPI get_db() dependency & transaction helper
│   ├── models/
│   │   ├── __init__.py
│   │   └── base.py         # DeclarativeBase, constraint naming conventions & mixins
│   ├── schemas/
│   │   ├── __init__.py
│   │   ├── error.py        # Standardized API error response schemas
│   │   └── system.py       # Pydantic request/response schemas
│   ├── services/
│   │   ├── __init__.py
│   │   └── health.py       # Modular liveness and readiness check services
│   ├── repositories/       # Data-access and persistence abstractions
│   └── utils/              # Shared stateless helper utilities
├── requirements/
│   ├── base.txt            # Core runtime dependencies
│   └── dev.txt             # Development dependencies (includes base.txt)
├── alembic.ini             # Alembic configuration (URL loaded from Settings at runtime)
├── alembic/
│   ├── env.py              # Online/offline migration runner using Settings & Base.metadata
│   ├── script.py.mako      # Migration revision template
│   └── versions/           # Generated migration scripts
├── .env.example            # Documented backend environment variables
└── README.md
```

## Layer Responsibilities & Import Conventions

- **Entry Point (`app/main.py`)**: Instantiates FastAPI via `create_app()` and attaches `app.api.router.api_router`. Contains no endpoint definitions or business logic.
- **API Layer (`app/api/`)**: HTTP routers, request/response wiring, and versioned namespaces (`app/api/v1/`). Calls `services/` and validates with `schemas/`; does not access `repositories/` or `db/` directly.
- **Core (`app/core/`)**: Application metadata, environment settings, logging, and cross-cutting configuration.
- **Schemas (`app/schemas/`)**: Pydantic models for request validation and response serialization.
- **Services (`app/services/`)**: Domain rules and orchestration, independent of FastAPI HTTP objects.
- **Repositories (`app/repositories/`)**: Persistence abstractions encapsulating database queries over `models/`.
- **Imports**: Always use absolute imports anchored at `app.` (e.g., `from app.core.metadata import APP_NAME`) and run commands from `backend/`.

## Getting Started

### Prerequisites

- Python 3.11+ (tested with Python 3.13)

### 1. Create a Virtual Environment

```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate
```

### 2. Install Dependencies

```bash
pip install --upgrade pip
pip install -r requirements/dev.txt
```

For production-only dependencies:

```bash
pip install -r requirements/base.txt
```

### 3. Run the Development Server

```bash
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

Once running, the service and documentation are available at:

- **Root Status (`GET /`)**: `http://localhost:8000/`
- **Liveness Probe (`GET /health`)**: `http://localhost:8000/health`
- **Readiness Probe (`GET /ready`)**: `http://localhost:8000/ready`
- **Swagger UI (`/docs`)**: `http://localhost:8000/docs`
- **ReDoc (`/redoc`)**: `http://localhost:8000/redoc`
- **OpenAPI Schema**: `http://localhost:8000/openapi.json`

## Health Checks & API Documentation

- **`GET /health`**: Liveness check returning service `name`, `version`, `environment`, and `status: "healthy"`.
- **`GET /ready`**: Modular readiness check (`app/services/health.py`) returning aggregated `status` (`"ready"` / `"not_ready"`) and per-component status (`checks.application`), ready for future database and LLM provider checks.
- **OpenAPI Docs**: Organized under `System` and `Health` tags with typed success schemas and the standardized `ErrorResponse` schema.

## Configuration

Settings are managed via **Pydantic Settings** in `app/core/config.py` (`Settings` and `get_settings()`). Configuration is loaded from environment variables and an optional local `backend/.env` file, and validated on startup.

### Setup

```bash
cd backend
cp .env.example .env
```

### Supported Environment Variables

| Variable | Default | Description |
| --- | --- | --- |
| `APP_NAME` | `RootCause AI` | Application display name |
| `APP_VERSION` | `0.1.0` | Semantic API version |
| `APP_ENV` | `development` | `development`, `staging`, `production`, or `test` |
| `DEBUG` | `false` | FastAPI debug mode (forbidden when `APP_ENV=production`) |
| `API_V1_PREFIX` | `/api/v1` | URL prefix for v1 API routes |
| `CORS_ORIGINS` | `http://localhost:5173` | Comma-separated list or JSON array of allowed origins |
| `DATABASE_URL` | `None` | Future Neon PostgreSQL URL (`SecretStr`, masked in logs) |
| `LLM_PROVIDER` | `None` | Future LLM provider identifier (e.g. `gemini`) |
| `LLM_API_KEY` | `None` | Future LLM API key (`SecretStr`, masked in logs) |
| `LLM_MODEL` | `None` | Future LLM model identifier |

- Never commit `.env` files or real credentials to Git (excluded in `.gitignore`).
- In production on Google Cloud Run, inject configuration via environment variables and Google Secret Manager.

## Error Handling & Logging

- **Standard Error Format**: All handled application exceptions (`AppException`), request validation errors (`422`), HTTP errors, and unexpected `500` errors return a consistent JSON envelope (`ErrorResponse`):
  ```json
  {
    "error": {
      "code": "ERROR_CODE",
      "message": "Human-readable message",
      "correlation_id": "request-correlation-id"
    }
  }
  ```
- **Correlation IDs**: Every request receives an `X-Correlation-ID` response header (preserving a valid incoming `X-Correlation-ID` / `X-Request-ID` header or generating a UUID) and attaches it to all log records for that request. `CORSMiddleware` explicitly exposes `X-Correlation-ID` to allowed frontend origins (`CORS_ORIGINS`).
- **Secret Safety**: Client responses never include stack traces, internal paths, or raw validation inputs; log filters redact common credential patterns (`postgresql://`, `Bearer`, `password`, `api_key`).

## Running Tests

```bash
cd backend
.venv/bin/pytest ../tests/backend
```

## Database Engine & Session Management (SQLAlchemy 2.x + Psycopg 3)

- `app/db/engine.py` configures a synchronous SQLAlchemy 2.x `Engine` using Psycopg 3 (`postgresql+psycopg://`) with Neon-oriented pooling defaults (`pool_pre_ping=True`, `pool_size=5`, `max_overflow=10`, `pool_recycle=300`) and SSL enforcement for remote hosts.
- `app/db/session.py` provides `get_session_factory()`, `get_db()` (one `Session` per FastAPI request, always closed in `finally`), and `transactional_session(session)` for explicit write boundaries.
- **Transaction Convention**: `get_db()` does **not** auto-commit requests. Read operations require no commit; write operations should explicitly call `db.commit()` or use `with transactional_session(db):`. Any unhandled exception triggers `db.rollback()`, and `SQLAlchemyError` / `DatabaseConfigError` map safely to `DatabaseUnavailableException` (`503`).
- Verify connectivity to your configured `DATABASE_URL` with:
  ```bash
  cd backend
  .venv/bin/python -c "from app.db import verify_database_connectivity; print(verify_database_connectivity())"
  ```

## ORM Base & Model Conventions (`app/models/`)

- `app/models/base.py` defines `Base(DeclarativeBase)` with `NAMING_CONVENTION` (`ix_`, `uq_`, `ck_`, `fk_`, `pk_`) attached to `Base.metadata` for consistent PostgreSQL constraint names and future Alembic autogeneration.
- `UUIDPrimaryKeyMixin` provides a `Uuid(as_uuid=True)` primary key (`id`) defaulted to `uuid.uuid4`.
- `TimestampMixin` provides timezone-aware UTC `created_at` and `updated_at` (`DateTime(timezone=True)`) columns using `utc_now()` and `func.now()`.

## Database Migrations (Alembic)

Alembic is configured in `backend/alembic.ini` and `backend/alembic/env.py` to read `DATABASE_URL` from `app.core.config.get_settings()` and inspect `app.models.Base.metadata` (including `NAMING_CONVENTION`). Migrations are **not** run automatically on app startup.

Run all Alembic commands from `backend/` with the virtual environment activated:

```bash
cd backend
source .venv/bin/activate

# Check current revision
alembic current

# Create an autogenerated migration after adding/updating models
alembic revision --autogenerate -m "describe_change"

# Apply all pending migrations
alembic upgrade head

# Roll back the most recent migration
alembic downgrade -1

# Preview SQL in offline mode without executing
alembic upgrade head --sql
```

## Authentication, Workspaces & Security Boundaries (WP-06)

- **Authentication (`/api/v1/auth`):** Argon2id (`pwdlib[argon2]`), HS256 JWT access tokens (`15m` default), opaque rotating `HttpOnly` refresh cookies (`7d` default) with session family reuse detection, single-use password-reset tokens, and mandatory first-login password change (`must_change_password`).
- **Workspace & RBAC Isolation (`/api/v1/workspaces`):** All workspace-scoped routes require active `WorkspaceMembership` (`get_workspace_context`). Workspace roles are `workspace_admin`, `analyst`, and `reviewer`. Last-active `WorkspaceAdmin` demotion/removal is prevented using PostgreSQL row locking.
- **Platform Administration (`/api/v1/admin`):** Restricted to `is_super_admin=True` (`require_super_admin`). Super Admins manage platform users, workspace lifecycle, and platform-level audit logs (`workspace_id IS NULL`), and never receive implicit access to workspace records or workspace audit logs (`/api/v1/workspaces/{workspace_id}/audit-logs`).
- **Testing:** Run the backend suite against an isolated PostgreSQL test database (never the primary Neon database):

```bash
cd backend
DATABASE_URL="postgresql+psycopg://<user>@localhost:5432/rootcause_wp06_test?sslmode=disable" .venv/bin/pytest ../tests/backend
```
