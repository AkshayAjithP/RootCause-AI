# RootCause AI

RootCause AI is a modular full-stack web application designed to help teams investigate, analyze, and resolve root causes efficiently.

## Technology Stack

| Layer | Technology |
| --- | --- |
| **Frontend** | React, TypeScript, Vite |
| **Backend** | Python, FastAPI |
| **Database** | Neon PostgreSQL (SQLAlchemy + Alembic planned) |
| **Deployment** | Google Cloud Run |
| **Version Control** | GitHub |

## Repository Structure

```text
RootCause AI/
├── frontend/          # React + TypeScript + Vite web application
├── backend/           # Python + FastAPI service
├── docs/              # Architecture, design, and developer documentation
│   └── architecture/  # System and technical architecture documents
├── tests/             # Cross-service, integration, and end-to-end tests
├── infra/             # Google Cloud Run and container deployment configs
├── .gitignore         # Git ignore rules for Python, Node.js, env, and build artifacts
└── README.md          # Project overview and repository guide
```

### Directory Responsibilities

- **`frontend/`**: Modular React + TypeScript application organized by application shell, shared UI components, feature modules, hooks, API client utilities, and runtime environment configuration.
- **`backend/`**: Layered FastAPI application separating API routing (`api/`), configuration and cross-cutting concerns (`core/`), database session/engine setup (`db/`), ORM models (`models/`), Pydantic schemas (`schemas/`), business logic (`services/`), and data access (`repositories/`).
- **`docs/`**: Technical documentation, starting with [Architecture Overview](docs/architecture/overview.md).
- **`tests/`**: Centralized test suites organized into `backend/`, `frontend/`, and `e2e/` layers.
- **`infra/`**: Deployment manifests and containerization configurations targeting Google Cloud Run (`cloudrun/` and `docker/`).

## Configuration & Secrets Management

All environment-specific configuration and secrets are kept outside source code:

- Never commit `.env` files, API keys, database credentials, or service account keys.
- Use `.env.example` templates inside `frontend/` and `backend/` for local development and `docker compose` injection.
- Backend `APP_ENV` (`development`, `test`, `staging`, `production`) enforces environment-specific startup validation: `staging` and `production` require `DATABASE_URL`, `JWT_SECRET_KEY` (>= 32 chars), `DEBUG=false`, HTTPS `CORS_ORIGINS` and `FRONTEND_BASE_URL`, and default to structured JSON `stdout` logging (`LOG_FORMAT=json`) with `SensitiveDataFilter` redaction. OpenAPI `/docs` is disabled by default in `production` unless `ENABLE_DOCS=true`.
- Frontend `VITE_*` variables are embedded at Vite build time (`npm run build`) and must contain public client-safe values only.
- In production/staging on Google Cloud Run, inject non-secret config via Cloud Run environment variables and sensitive values (`DATABASE_URL`, `JWT_SECRET_KEY`, `LLM_API_KEY`) via Google Secret Manager (see [Infrastructure Guide](infra/README.md)).

## Documentation

- [Architecture Overview](docs/architecture/overview.md)
- [Frontend Guide](frontend/README.md)
- [Backend Guide](backend/README.md)
- [Testing Guide](tests/README.md)
- [Infrastructure Guide](infra/README.md)

## Status

- **Milestone 01 (WP-01 – WP-08)**: Repository architecture, React/TypeScript frontend, FastAPI backend, PostgreSQL/Alembic foundation, frontend/backend integration, environment/Docker/Cloud Run configuration, automated Testing & GitHub Actions CI pipeline (`.github/workflows/ci.yml`), and staging deployment setup.
- **Milestone 02 (WP-01 – WP-06)**: Multi-tenant authentication & workspace management:
  - **Authentication & Sessions**: Argon2id password hashing, short-lived JWT access tokens (in-memory on frontend), rotating `HttpOnly` refresh cookies with reuse detection, CSRF (`X-Requested-With: RootCauseUI` + `Origin`) validation, mandatory first-login password change, and forgot/reset password flows.
  - **Workspaces, RBAC & Isolation**: Workspace-scoped `X-Workspace-ID` isolation, `workspace_admin` / `analyst` / `reviewer` roles, invitation lifecycle, last-admin protection, and Platform Super Admin isolation (no implicit workspace access).
  - **Administration UI & Design System**: Platform Super Admin console (users, workspaces, platform audit logs), Workspace Admin console (members, invitations, workspace settings, workspace audit logs), and Cream/Ink/Burnt Orange light theme alongside the existing dark theme.

See [Testing Guide](tests/README.md) for local and CI verification commands.
