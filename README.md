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
- Use `.env.example` templates inside `frontend/` and `backend/` to document required environment variables.
- In production on Google Cloud Run, inject configuration via Cloud Run environment variables and Secret Manager.

## Documentation

- [Architecture Overview](docs/architecture/overview.md)
- [Frontend Guide](frontend/README.md)
- [Backend Guide](backend/README.md)
- [Testing Guide](tests/README.md)
- [Infrastructure Guide](infra/README.md)

## Status

**Milestone 01 (WP-01 through WP-06)** is implemented:
- **Foundation & Database:** React + TypeScript + Vite frontend, FastAPI backend, SQLAlchemy 2.x + Alembic PostgreSQL migrations.
- **Authentication & Multi-Tenant Isolation (WP-06):**
  - Invite-only onboarding with Argon2id password hashing, mandatory first-login password change, short-lived JWT access tokens (in-memory on frontend), and rotating `HttpOnly` refresh cookies with reuse detection.
  - Strict role separation between platform **Super Admin** (manages users, workspaces, and platform-level audit logs `workspace_id IS NULL`) and workspace roles (**Workspace Admin**, **Analyst**, **Reviewer**). Super Admins have no implicit access to workspace records or workspace audit logs without explicit active membership.
  - Administration UI at `/administration` for Platform Users, Platform Workspaces, Platform Audit Logs, Workspace Members, Invitations, Workspace Settings, and Workspace Audit Logs.
