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
│   ├── db/                 # Database engine, session lifecycle, and base metadata (later)
│   ├── models/             # SQLAlchemy ORM models (later)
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
├── alembic/                # Database migration environment and versions (later)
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
- **Correlation IDs**: Every request receives an `X-Correlation-ID` response header (preserving a valid incoming `X-Correlation-ID` / `X-Request-ID` header or generating a UUID) and attaches it to all log records for that request.
- **Secret Safety**: Client responses never include stack traces, internal paths, or raw validation inputs; log filters redact common credential patterns (`postgresql://`, `Bearer`, `password`, `api_key`).
