# Backend (`backend/`)

Python + FastAPI backend service for RootCause AI, backed by Neon PostgreSQL (SQLAlchemy + Alembic planned).

## Folder Structure

```text
backend/
├── app/
│   ├── api/           # HTTP routers, dependencies, and versioned endpoints (v1/)
│   ├── core/          # Environment settings, logging, security, and middleware setup
│   ├── db/            # Database engine, session lifecycle, and base metadata
│   ├── models/        # SQLAlchemy ORM models (added in later milestones)
│   ├── schemas/       # Pydantic request/response schemas
│   ├── services/      # Domain and application business logic
│   ├── repositories/  # Data-access / persistence abstractions
│   └── utils/         # Shared backend helper utilities
├── alembic/           # Database migration environment and versions (added later)
├── .env.example       # Documented backend environment variables
└── README.md
```

## Configuration

- Copy `.env.example` to `.env` for local development (ignored by Git).
- All secrets (`DATABASE_URL`, signing keys, third-party API keys) must be provided via environment variables or Google Secret Manager in Cloud Run—never hardcoded in source files.
