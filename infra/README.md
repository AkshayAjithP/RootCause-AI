# Infrastructure (`infra/`)

Containerization and Google Cloud Run configuration templates for RootCause AI.

## Layout

```text
infra/
├── docker/
│   ├── backend.Dockerfile   # Non-root Python 3.13 FastAPI image (listens on $PORT, default 8080)
│   ├── frontend.Dockerfile  # Multi-stage Vite build + unprivileged Nginx runtime on port 8080
│   └── nginx.conf           # SPA fallback + /healthz probe
├── cloudrun/
│   ├── backend.service.yaml  # Parameterized Cloud Run backend template with Secret Manager references
│   ├── frontend.service.yaml # Parameterized Cloud Run frontend template
│   └── render.py             # Validates and renders ${VAR} placeholders into deployable YAML
└── README.md
```

## Local Docker Compose

From the repository root:

```bash
cp backend/.env.example backend/.env
# Fill in DATABASE_URL and other required local variables in backend/.env
docker compose config
docker compose up --build
```

- **Frontend:** `http://localhost:5173` (Nginx container port `8080`)
- **Backend:** `http://localhost:8000` (Uvicorn container port `8000`)
- `.dockerignore` prevents `.env`, `.venv/`, `node_modules/`, and `frontend/dist/` from entering Docker build contexts.

## Google Cloud Run & Secret Manager

### Template Parameters

Both [`backend.service.yaml`](cloudrun/backend.service.yaml) and [`frontend.service.yaml`](cloudrun/frontend.service.yaml) use `${VAR}` placeholders. Never pass unrendered templates directly to `gcloud run services replace`; render them first using [`render.py`](cloudrun/render.py), which enforces all required variables and validates YAML types.

| Variable | Staging Example | Production Example |
| :--- | :--- | :--- |
| `SERVICE_NAME` | `rootcause-ai-backend-staging` / `rootcause-ai-frontend-staging` | `rootcause-ai-backend` / `rootcause-ai-frontend` |
| `ENVIRONMENT` | `staging` | `production` |
| `PROJECT_ID` | `rootcause-ai-staging` | Dedicated production GCP project ID |
| `REGION` | `asia-south1` | Target production region |
| `TAG` | Immutable Git commit SHA | Immutable Git commit SHA |
| `FRONTEND_ORIGIN` | Deployed `https://*.run.app` frontend URL | Production `https://...` frontend URL |
| `ENABLE_DOCS` | `"true"` (optional) | `"false"` |
| `COOKIE_SAMESITE` | `"none"` (separate `*.run.app` origins) or `"lax"` (shared custom domain) | `"none"` or `"lax"` (matching domain topology) |

### Rendering Staging & Production Manifests

Render staging manifests to temporary files (outside Git) before `gcloud run services replace`:

```bash
# Backend (staging)
SERVICE_NAME=rootcause-ai-backend-staging \
ENVIRONMENT=staging \
PROJECT_ID=rootcause-ai-staging \
REGION=asia-south1 \
TAG=<COMMIT_SHA> \
FRONTEND_ORIGIN=https://<FRONTEND_STAGING_HOST> \
ENABLE_DOCS=true \
COOKIE_SAMESITE=none \
python3 infra/cloudrun/render.py infra/cloudrun/backend.service.yaml -o /tmp/backend.staging.yaml

# Frontend (staging)
SERVICE_NAME=rootcause-ai-frontend-staging \
ENVIRONMENT=staging \
PROJECT_ID=rootcause-ai-staging \
REGION=asia-south1 \
TAG=<COMMIT_SHA> \
python3 infra/cloudrun/render.py infra/cloudrun/frontend.service.yaml -o /tmp/frontend.staging.yaml
```

For **production** (prepared only; not deployed in M01), supply the production GCP project ID, `ENVIRONMENT=production`, `ENABLE_DOCS=false`, and the production `FRONTEND_ORIGIN` via GitHub Environment `production` variables.

### Required Backend Secrets & Environment Rules

- **Secret Manager references:**
  - `rootcause-database-url` -> `DATABASE_URL`
  - `rootcause-jwt-secret-key` -> `JWT_SECRET_KEY` (>= 32 characters)
  - Unused optional secrets (such as `rootcause-llm-api-key`) are omitted until LLM features are enabled.
- **Runtime service account:** Grant `roles/secretmanager.secretAccessor` on the above secrets only to `rootcause-backend@PROJECT_ID.iam.gserviceaccount.com`.
- **Staging & production rules:**
  - `APP_ENV=staging` or `production` requires `DATABASE_URL`, `JWT_SECRET_KEY`, `DEBUG=false`, and explicit HTTPS `CORS_ORIGINS` + `FRONTEND_BASE_URL` (no wildcards).
  - Structured JSON logs are written to `stdout` (`LOG_FORMAT=json`) for Cloud Logging.
  - `GET /health` reports fast process liveness; `GET /ready` verifies PostgreSQL connectivity (`SELECT 1`, 5s TCP `connect_timeout`) and returns HTTP `503` (`status: "not_ready"`) if the database is unreachable.

### Frontend Build-Time Variables

- `VITE_APP_NAME`, `VITE_APP_ENV`, `VITE_API_BASE_URL`, and `VITE_API_TIMEOUT_MS` are baked into the static bundle during `docker build` (`frontend.Dockerfile`).
- Never pass backend secrets, database URLs, or private keys as `VITE_*` build args.

## Deployment Pipeline Decisions (WP-08)

- **CI gating:** Staging deployment runs only after the WP-07 `CI` workflow on the `main` branch completes with `conclusion == 'success'`.
- **Exact commit checkout:** Automated deployment checks out and deploys `github.event.workflow_run.head_sha` (the exact CI-verified commit) and tags container images with that SHA.
- **Manual dispatch:** Manual `workflow_dispatch` triggers remain separately controlled and gated.
- **Database safety:** Never expose Neon connection strings or credentials in workflows, logs, or templates. Verify Neon staging branch data inheritance (schema-only vs. parent data copy) before creating the staging branch.
