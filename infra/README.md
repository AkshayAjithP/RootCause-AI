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
│   ├── backend.service.yaml  # Cloud Run backend template with Secret Manager references
│   └── frontend.service.yaml # Cloud Run frontend template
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

- **Backend secrets** (`DATABASE_URL`, `JWT_SECRET_KEY`, `LLM_API_KEY`) are referenced via Google Secret Manager (`secretKeyRef`), never hardcoded in YAML or Docker images.
- **Staging & production rules:**
  - `APP_ENV=staging` or `production` requires `DATABASE_URL`, `JWT_SECRET_KEY` (>= 32 chars), `DEBUG=false`, and HTTPS `CORS_ORIGINS` + `FRONTEND_BASE_URL`.
  - Structured JSON logs are written to `stdout` (`LOG_FORMAT=json`) for Cloud Logging.
  - OpenAPI docs are disabled in `production` (`ENABLE_DOCS=false`) unless explicitly overridden.
- **Frontend build args:** `VITE_APP_NAME`, `VITE_APP_ENV`, `VITE_API_BASE_URL`, and `VITE_API_TIMEOUT_MS` are baked into the static bundle during `docker build` (`frontend.Dockerfile`). Never pass backend secrets as `VITE_*` build args.
