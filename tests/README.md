# Tests (`tests/`)

Centralized test suites and quality verification guide for RootCause AI.

## Structure

- `tests/backend/` — Pytest unit and integration tests:
  - `test_health_and_cors.py`: Root, `/health`, `/ready`, CORS, and standardized error responses.
  - `test_config_and_logging.py`: Environment validation, JSON/text logging, secret redaction, and OpenAPI docs gating.
  - `test_database_and_migrations.py`: PostgreSQL URL normalization, `SELECT 1` connectivity, session commit/rollback/cleanup, `Base` metadata conventions, and isolated-schema Alembic upgrade/downgrade tests.
- `frontend/src/**/__tests__/` — Vitest unit and component tests (`jsdom` + Testing Library):
  - `apiClient.test.ts`, `env.test.ts`, `healthIntegration.test.tsx`, `appShell.test.tsx`.
- `tests/e2e/` — Reserved for end-to-end suites.

## Local Execution

### Backend
```bash
backend/.venv/bin/ruff check backend tests/backend
cd backend && .venv/bin/python -m compileall app
DATABASE_URL="postgresql+psycopg://<user>@localhost:5432/rootcause_wp06_test?sslmode=disable" .venv/bin/pytest ../tests/backend
```

> **Safety:** Never set `DATABASE_URL` to a Neon development/production database when running `pytest`; `test_database_and_migrations.py` explicitly blocks `neon.tech` and `/neondb` URLs.

### Frontend
```bash
cd frontend
npm run lint
npm run typecheck
npm test
npm run build
```

## CI Pipeline

`.github/workflows/ci.yml` runs on pull requests to `main` and pushes to `main` / `milestone-*`:
- **Backend Quality:** Python 3.13 + PostgreSQL 17 service container (`rootcause_test`), `ruff`, `compileall`, and `pytest`.
- **Frontend Quality:** Node 22, `npm ci`, `npm run lint`, `npm run typecheck`, `npm test`, and `npm run build`.
- **Infrastructure Validation:** `docker compose config --quiet` using non-secret placeholder env vars.
