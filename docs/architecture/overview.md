# RootCause AI – Architecture Overview

## 1. Purpose

This document defines the high-level repository and system architecture for **RootCause AI**. It establishes clear boundaries between the client application, backend API service, database layer, testing suites, and cloud deployment infrastructure before feature development begins.

---

## 2. System Context

RootCause AI is structured as a decoupled full-stack application:

```text
[ Browser / Client ]
        │
        │ HTTPS (REST / JSON)
        ▼
[ Frontend: React + TypeScript + Vite ]  (Cloud Run / Static CDN)
        │
        │ HTTPS (API Requests)
        ▼
[ Backend: Python + FastAPI ]            (Google Cloud Run)
        │
        │ TLS (PostgreSQL Protocol)
        ▼
[ Database: Neon PostgreSQL ]            (Managed Serverless Postgres)
```

---

## 3. Monorepo Layout

The repository is organized into five top-level domains:

| Directory | Responsibility |
| --- | --- |
| `frontend/` | React + TypeScript + Vite SPA |
| `backend/` | Python + FastAPI REST API service |
| `docs/` | Architecture, ADRs, and operational documentation |
| `tests/` | Cross-service, unit, integration, and E2E test suites |
| `infra/` | Containerization and Google Cloud Run deployment configurations |

Keeping `frontend/` and `backend/` in a single GitHub repository enables coordinated API contract changes, unified documentation, and streamlined CI/CD while maintaining independent build and deployment lifecycles.

---

## 4. Frontend Architecture (`frontend/`)

The frontend follows a **feature-based modular architecture**:

- `src/app/` — Application bootstrap, routing configuration, and top-level providers.
- `src/features/` — Domain-specific vertical slices (each feature can house its own components, hooks, API calls, and types).
- `src/pages/` — Route-level views composing features and shared components.
- `src/components/` — Reusable, domain-agnostic UI primitives.
- `src/hooks/` — Shared React hooks.
- `src/lib/` — Shared utilities and typed HTTP/API client setup.
- `src/config/` — Typed runtime configuration sourced from `import.meta.env` (`VITE_*` variables only).
- `src/styles/` — Global styles and design tokens.
- `src/types/` — Shared TypeScript types.

---

## 5. Backend Architecture (`backend/`)

The backend follows a **layered service architecture** to separate HTTP transport, business logic, and persistence:

- `app/api/` — FastAPI routers, dependency injection, and versioned route namespaces (`v1/`).
- `app/core/` — Application settings (loaded from environment variables), logging, security, and middleware.
- `app/schemas/` — Pydantic models for request validation and response serialization.
- `app/services/` — Core business logic and orchestration, decoupled from FastAPI HTTP objects.
- `app/repositories/` — Data access abstractions encapsulating database queries.
- `app/models/` — SQLAlchemy ORM models (to be introduced with database setup).
- `app/db/` — Async/sync database engine, session lifecycle, and declarative base (to be introduced later).
- `alembic/` — Schema migration history managed by Alembic (to be introduced later).

---

## 6. Data & Persistence Strategy

- **Engine**: Neon PostgreSQL (serverless Postgres with branching support for development/staging/production).
- **ORM & Migrations (Planned)**: SQLAlchemy + Alembic inside `backend/app/db/`, `backend/app/models/`, and `backend/alembic/`.
- **Connection Security**: SSL/TLS required (`sslmode=require`) via `DATABASE_URL` injected at runtime.

---

## 7. Deployment & Infrastructure (`infra/`)

- **Target Platform**: Google Cloud Run for containerized backend (and frontend serving, unless fronted by a static host/CDN).
- **Containers**: Dockerfiles and runtime configurations live under `infra/docker/`.
- **Cloud Run Specs**: Service definitions and deployment scripts/manifests live under `infra/cloudrun/`.
- **Stateless Design**: Both services are designed to be stateless so Cloud Run can scale horizontally from zero.

---

## 8. Configuration & Secrets Boundaries

- No secrets, API keys, or credentials are stored in source code or committed to Git.
- Local development uses `.env` files (gitignored) modeled after `.env.example` templates in `frontend/` and `backend/`.
- Production deployments inject non-sensitive config as Cloud Run environment variables and sensitive credentials via Google Secret Manager.
- Only public, non-sensitive values (`VITE_*`) are exposed to the frontend bundle.

---

## 9. Open Architectural Decisions

The following decisions are intentionally deferred to upcoming milestones:

1. **Frontend Hosting Mode**: Serve the Vite production build via an Nginx/static container on Cloud Run vs. Cloud Storage + Cloud CDN / Firebase Hosting.
2. **Authentication Provider**: Selection of identity/auth mechanism (e.g., JWT-based auth, OAuth2/OIDC, or managed auth provider).
3. **Database Driver**: Async (`asyncpg` / `psycopg` v3 async) vs. sync SQLAlchemy engine configuration depending on workload concurrency needs.
4. **CI/CD Pipeline**: GitHub Actions workflow structure for linting, testing, container builds, and Cloud Run deployments.
