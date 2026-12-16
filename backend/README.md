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
| `DEBUG` | `false` | FastAPI debug mode (forbidden in `staging` and `production`) |
| `LOG_LEVEL` | `INFO` (`DEBUG` if `DEBUG=true`) | Python log level (`DEBUG`, `INFO`, `WARNING`, `ERROR`, `CRITICAL`) |
| `LOG_FORMAT` | `text` (`json` in `staging`/`production`) | Log formatter (`text` or structured Cloud Logging `json`) |
| `ENABLE_DOCS` | `true` (`false` in `production`) | Expose `/docs`, `/redoc`, and `/openapi.json` |
| `API_V1_PREFIX` | `/api/v1` | URL prefix for v1 API routes |
| `CORS_ORIGINS` | `http://localhost:5173` | Explicit origins (required & HTTPS-only in `staging`/`production`; `*` forbidden) |
| `FRONTEND_BASE_URL` | `http://localhost:5173` | Base frontend URL (required & HTTPS-only in `staging`/`production`) |
| `DATABASE_URL` | `None` | Neon PostgreSQL URL (`postgresql://` or `postgresql+psycopg://`; required in `staging`/`production`) |
| `JWT_SECRET_KEY` | `None` | JWT signing secret (`>=32` chars; required in `staging`/`production`) |
| `COOKIE_SECURE` | `false` (`true` in `staging`/`production`) | `Secure` flag for cookies |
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

## Authentication, Workspaces & Administration APIs

- **Authentication (`/api/v1/auth/*`)**:
  - `POST /login`, `POST /refresh`, `POST /logout`, `POST /logout-all`, `POST /change-password`, `GET /me`, `POST /forgot-password`, `POST /reset-password`.
  - Uses Argon2id password hashing, short-lived Bearer JWT access tokens, rotating `HttpOnly` refresh cookies (`path=/api/v1/auth`), refresh-token reuse detection, and `X-Requested-With: RootCauseUI` + `CORS_ORIGINS` verification on cookie-auth endpoints.
- **Workspaces & RBAC (`/api/v1/workspaces/*`)**:
  - Enforces `X-Workspace-ID` isolation and active membership checks (`workspace_admin`, `analyst`, `reviewer`), last-admin protection on role changes/removals, invitation lifecycle (`create`, `resend`, `accept`, `revoke`), and workspace-scoped audit logs (`GET /{workspace_id}/audit-logs`).
- **Platform Super Admin (`/api/v1/admin/*`)**:
  - Restricted to `is_super_admin=True`: paginated user/workspace management, one-time temporary password provisioning, user/workspace status toggles (with self-deactivation protection), and platform-level audit logs (`workspace_id IS NULL`). Super Admins have no implicit workspace access.

## M03 Financial & Import Schema (`app/models/imports.py`, `app/models/financial.py`)

- **Import Lifecycle & Vendor Master**: `vendors`, `column_mappings`, `import_batches`, `import_files` (private object-storage metadata + SHA-256 `file_hash`), `import_records` (immutable row lineage + `row_hash`), and `validation_issues`.
- **Financial Documents & Line Items**: `purchase_orders` / `purchase_order_lines`, `goods_receipts` / `goods_receipt_lines`, `invoices` / `invoice_lines` (supporting `standard_invoice` + `credit_note` via positive `Numeric(18, 4)` amounts and `financial_direction`), and `payments`.
- **Tenant Integrity**: Every M03 table is scoped by `workspace_id` (`ON DELETE RESTRICT`) and uses composite `(workspace_id, id)` foreign keys to prevent cross-workspace record linking.

## Linting & Testing

```bash
# Run Ruff lint check from repository root
backend/.venv/bin/ruff check backend tests/backend

# Run Python compilation and Pytest against an isolated PostgreSQL test database
cd backend
.venv/bin/python -m compileall app
DATABASE_URL="postgresql+psycopg://<user>@localhost:5432/rootcause_wp06_test?sslmode=disable" .venv/bin/pytest ../tests/backend
```

Never point `DATABASE_URL` at a Neon development/production database when running `pytest`.
