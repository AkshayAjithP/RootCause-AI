# RootCause AI – Milestone 01 – WP-05
## Frontend / Backend Integration — Implementation Plan

> **Scope**: Planning document for **WP-05 (Frontend / Backend Integration)**.  
> **Constraints**: No authentication, no financial business APIs, no database schema changes, and no redesign of the existing Overview dashboard, theme system, or routing structure.

---

## 1. Current Architecture Findings (Verified)

### Frontend (`frontend/`)
- **Stack**: React `19.3.1`, TypeScript `7.0.2` (strict mode in `tsconfig.app.json` and `tsconfig.node.json`), Vite `8.4.2`, Tailwind CSS `4.3.5` (`@tailwindcss/vite`), `react-router-dom` `7.18.7`, `lucide-react` `1.91.0`.
- **Entry & Routing**:
  - `src/app/App.tsx` wraps `<BrowserRouter>` and `<AppRouter />` inside `<ErrorBoundary>` and `<ThemeProvider>`.
  - `src/app/router.tsx` mounts `<DashboardLayout />` with routes from `src/config/navigation.ts` (`/overview` -> `OverviewPage`, 7 module routes -> `ModulePlaceholderPage`, `*` -> `NotFoundPage`).
- **UI & Feedback Primitives (`src/components/ui/`)**:
  - Existing reusable `Badge`, `Button`, `Card`, `EmptyState`, `ErrorBoundary`, `ErrorState`, and `LoadingState` components already support light/dark themes and ARIA roles.
- **Configuration & Data**:
  - `frontend/.env.example` defines `VITE_APP_NAME=RootCause AI` and `VITE_API_BASE_URL=http://localhost:8000/api/v1`.
  - `frontend/src/config/` contains only `navigation.ts` (no `env.ts` runtime config module yet).
  - `frontend/src/lib/` is empty (contains `.gitkeep` only; no HTTP client exists).
  - `frontend/src/pages/OverviewPage.tsx` renders static mock data from `src/features/overview/mockData.ts`.

### Backend (`backend/`)
- **Stack**: Python `3.13.5`, FastAPI `0.168.0`, Pydantic Settings `2.16.4`, Uvicorn `0.56.0`, SQLAlchemy `2.1.10`, Psycopg `3.3.10`, Alembic `1.20.1`.
- **Existing Endpoints**:
  - `GET /` (`app/api/system.py`) -> `200`, `RootStatusResponse` (`name`, `status`).
  - `GET /health` (`app/api/health.py`) -> `200`, `HealthResponse` (`name`, `version`, `environment`, `status`).
  - `GET /ready` (`app/api/health.py`) -> `200` (`503` if degraded), `ReadinessResponse` (`name`, `version`, `environment`, `status`, `checks`).
  - `app/api/v1/router.py` is mounted at `settings.API_V1_PREFIX` (`/api/v1`) and currently has no feature routes registered.
- **Middleware, CORS & Errors**:
  - `app/main.py` registers `CORSMiddleware` (`allow_origins=settings.CORS_ORIGINS`, `allow_credentials=True`, `allow_methods=["*"]`, `allow_headers=["*"]`) and `RequestContextMiddleware` (outermost).
  - **Gap identified**: `CORSMiddleware` does not currently set `expose_headers=["X-Correlation-ID"]`, which prevents browser `fetch()` code from reading `X-Correlation-ID` across origins (`localhost:5173` -> `localhost:8000`).
  - **Gap identified**: `frontend/.env.example` sets `VITE_API_BASE_URL=http://localhost:8000/api/v1`, whereas `/health` and `/ready` are mounted at the service root (`/health`, `/ready`), not under `/api/v1`.
  - `app/core/exceptions.py` normalizes `AppException`, `RequestValidationError` (`422`), `StarletteHTTPException`, and unhandled `Exception` (`500`) into `ErrorResponse` (`{ "error": { "code", "message", "correlation_id", "details"? } }`) with an `X-Correlation-ID` response header.

### Testing & Git
- `tests/frontend/` and `tests/backend/` currently contain `.gitkeep` placeholders only; `frontend/package.json` has no test runner; `backend/requirements/dev.txt` only includes `-r base.txt` (no `pytest` or `httpx`).
- `.gitignore` excludes `.env`, `.env.*` (except `!.env.example`), `frontend/dist/`, `node_modules/`, and `backend/.venv/`.

---

## 2. Proposed Frontend / Backend Integration Architecture

```text
[ React UI (Overview / Header Status) ]
        │
        ▼
[ useSystemHealth Hook ]  (loading / ready / unavailable / error states)
        │
        ▼
[ Centralized API Client (src/lib/apiClient.ts) ]
  - Base URL from src/config/env.ts (VITE_API_BASE_URL)
  - AbortController timeout (default 8000ms)
  - JSON parsing + ErrorResponse normalization -> ApiClientError
        │
        │ HTTPS / HTTP (Origin: http://localhost:5173)
        ▼
[ FastAPI Backend (http://localhost:8000) ]
  - RequestContextMiddleware (attaches X-Correlation-ID)
  - CORSMiddleware (allows frontend origin, exposes X-Correlation-ID)
  - GET /health & GET /ready -> HealthResponse / ReadinessResponse
```

### Key Architectural Decisions
1. **Native `fetch` + `AbortController` instead of `axios` or React Query**:
   - The browser's native `fetch` API covers JSON requests, headers, and cancellation/timeouts via `AbortController` with zero bundle or maintenance overhead. React Query can be introduced later if caching/pagination complexity warrants it.
2. **Service-Origin `VITE_API_BASE_URL`**:
   - Change `VITE_API_BASE_URL` in `frontend/.env.example` from `http://localhost:8000/api/v1` to `http://localhost:8000` (backend service origin), and optionally define `VITE_API_V1_PREFIX=/api/v1` (default `/api/v1`). This allows the client to call root probes (`/health`, `/ready`) and future `/api/v1/...` routes cleanly from a single base URL.
3. **Non-Intrusive Health Integration**:
   - Surface live backend connectivity status cleanly (e.g., a subtle status indicator or compact system health card/badge in `OverviewPage` or `Header`) using the existing `LoadingState`, `ErrorState`, and `Badge` design system—without altering the existing Overview mock data cards, tables, or layout structure.

---

## 3. Files to Create & Modify

### Create (Frontend)
- `frontend/src/config/env.ts` — typed runtime config loader reading `import.meta.env.VITE_API_BASE_URL` (validated, trailing-slash normalized, safe default `http://localhost:8000`) and `VITE_API_TIMEOUT_MS` (default `8000`).
- `frontend/src/types/api.ts` — TypeScript contracts matching backend `HealthResponse`, `ReadinessResponse`, `RootStatusResponse`, `ErrorResponse`, and normalized `ApiErrorInfo`.
- `frontend/src/lib/apiClient.ts` — centralized `apiRequest<T>()` / `apiClient` (`get`, `post`, etc.) with timeout handling, network/abort error mapping, and `ErrorResponse` parsing into `ApiClientError`.
- `frontend/src/lib/healthApi.ts` (or `frontend/src/features/system/healthApi.ts`) — typed wrappers `fetchHealth()` (`GET /health`) and `fetchReadiness()` (`GET /ready`).
- `frontend/src/hooks/useSystemHealth.ts` — React hook managing `status` (`loading` | `ready` | `unavailable` | `error`), `data`, `error`, and `refetch()` with cleanup on unmount.
- `frontend/src/components/system/BackendStatusBadge.tsx` (or `SystemHealthBanner.tsx`) — small, theme-aware UI component rendering live backend status using existing `Badge` / `ErrorState` / `LoadingState` patterns.

### Modify
- `frontend/.env.example` — update `VITE_API_BASE_URL=http://localhost:8000` and document `VITE_API_TIMEOUT_MS=8000`.
- `frontend/src/pages/OverviewPage.tsx` (and/or `Header.tsx`) — mount the non-intrusive backend health status indicator alongside the existing `Sample Data` badge or in a compact status strip.
- `frontend/README.md` — document environment variables, API client usage, and integration testing.
- `backend/app/main.py` — update `CORSMiddleware` to include `expose_headers=["X-Correlation-ID"]` and restrict `allow_methods` / `allow_headers` explicitly if desired (keeping `allow_origins=settings.CORS_ORIGINS`).
- `backend/.env.example` — document multiple local CORS origins (`http://localhost:5173,http://127.0.0.1:5173`) if needed for local browser consistency.
- `backend/README.md` — document CORS configuration and `X-Correlation-ID` header exposure.

### Test Files to Create
- `tests/backend/test_health_and_cors.py` — FastAPI integration tests verifying `/`, `/health`, `/ready`, `CORSMiddleware` preflight/origin headers, and `X-Correlation-ID` exposure.
- `frontend/src/lib/__tests__/apiClient.test.ts` (or `tests/frontend/`) — unit/integration tests for `apiClient` (success, backend `ErrorResponse` parsing, HTTP 503 readiness, network failure, and timeout abort).

---

## 4. Dependencies Required

| Side | Package | Purpose | Justification |
| --- | --- | --- | --- |
| **Frontend (Runtime)** | *None* | HTTP client & timeouts | Native `fetch` + `AbortController` satisfies all WP-05 requirements with zero bundle bloat. |
| **Frontend (Dev/Test)** | `vitest` | Unit/integration test runner | Lightweight, Vite-native TypeScript test runner to verify `apiClient` error/timeout handling. |
| **Backend (Dev/Test)** | `pytest`, `httpx` | API & CORS integration tests | Standard Starlette/FastAPI `TestClient` requires `httpx`; `pytest` runs backend test suites in `tests/backend/`. |

*(Installed only in `devDependencies` / `backend/requirements/dev.txt`; zero production runtime dependencies added.)*

---

## 5. API Contracts & Data Flow

### Backend Contracts (Existing)
- **`GET /health` -> `200 OK`**:
  ```json
  {
    "name": "RootCause AI",
    "version": "0.1.0",
    "environment": "development",
    "status": "healthy"
  }
  ```
- **`GET /ready` -> `200 OK` (or `503 Service Unavailable`)**:
  ```json
  {
    "name": "RootCause AI",
    "version": "0.1.0",
    "environment": "development",
    "status": "ready",
    "checks": {
      "application": { "status": "ready" }
    }
  }
  ```
- **Standard Error Envelope (`4xx` / `5xx`)**:
  ```json
  {
    "error": {
      "code": "DATABASE_UNAVAILABLE",
      "message": "Database service is currently unavailable.",
      "correlation_id": "abc123...",
      "details": [{ "field": "...", "message": "...", "type": "..." }]
    }
  }
  ```

### Frontend Data Flow
1. `useSystemHealth` calls `fetchReadiness()` (and/or `fetchHealth()`) on mount inside an `AbortController` effect.
2. `apiRequest()` builds `${env.apiBaseUrl}${path}`, sets `Accept: application/json` (and `Content-Type: application/json` when body is present), and starts a timeout timer (`AbortController`).
3. On response:
   - Reads `X-Correlation-ID` header if exposed.
   - If `response.ok` (`2xx`), parses JSON as `T`.
   - If `!response.ok`, attempts to parse `ErrorResponse` (`payload.error`) or `ReadinessResponse` (`status === "not_ready"` on `503`), throwing a typed `ApiClientError` containing `status`, `code`, `message`, `correlationId`, and `details`.
4. On `AbortError` (timeout) or `TypeError` (network unreachable/CORS blocked), throws `ApiClientError` with `code: "REQUEST_TIMEOUT"` or `code: "NETWORK_ERROR"` and a user-safe message.

---

## 6. Environment Configuration & CORS / Security

- **Frontend (`frontend/.env.example`)**:
  - `VITE_APP_NAME=RootCause AI`
  - `VITE_API_BASE_URL=http://localhost:8000`
  - `VITE_API_TIMEOUT_MS=8000`
  - **Security**: Only non-sensitive `VITE_*` variables are exposed to the browser bundle; `.env` remains gitignored.
- **Backend CORS (`backend/app/main.py` & `backend/app/core/config.py`)**:
  - Keep explicit origin allowlist via `CORS_ORIGINS` (never `*` in production—already enforced by `Settings.validate_environment_rules`).
  - Add `expose_headers=["X-Correlation-ID"]` to `CORSMiddleware` so the frontend can capture correlation IDs for diagnostics.
  - Because WP-05 does not use cookies or auth tokens, `allow_credentials=False` (or keeping `True` only with explicit origins) must never be paired with `*`.

---

## 7. Error-Handling Strategy

| Failure Scenario | Client Detection | `ApiClientError.code` | UI State Mapping |
| --- | --- | --- | --- |
| Backend reachable & ready (`200`) | `response.ok` | — | `ready` (success badge / version & env) |
| Backend unhealthy/not ready (`503`) | `!response.ok`, `status === 503` | `SERVICE_UNAVAILABLE` / `DATABASE_UNAVAILABLE` | `unavailable` (warning badge / retry) |
| Structured API error (`4xx`/`5xx`) | `ErrorResponse` JSON | `error.code` (includes `correlationId`) | `error` (`ErrorState` with retry) |
| Request exceeds timeout (`8000ms`) | `AbortController` `AbortError` | `REQUEST_TIMEOUT` | `error` (timeout message + retry) |
| Server offline / CORS failure | `fetch` `TypeError` | `NETWORK_ERROR` | `unavailable` ("Backend unreachable" + retry) |

No raw stack traces, internal hostnames, or credentials are ever displayed in the UI.

---

## 8. Implementation Order & Dependencies

1. **Backend CORS Header Exposure**: Update `CORSMiddleware` in `backend/app/main.py` (`expose_headers=["X-Correlation-ID"]`) and `backend/.env.example`.
2. **Frontend Env & Types**: Update `frontend/.env.example`; create `frontend/src/config/env.ts` and `frontend/src/types/api.ts`.
3. **Centralized API Client**: Create `frontend/src/lib/apiClient.ts` and `frontend/src/lib/healthApi.ts`.
4. **React Hook & UI Integration**: Create `frontend/src/hooks/useSystemHealth.ts` and `BackendStatusBadge` (integrating into `OverviewPage` / `Header` without altering existing dashboard sections).
5. **Testing Infrastructure & Verification**: Add `vitest` (frontend) and `pytest` + `httpx` (backend dev), write integration tests, and run full verification.
6. **Documentation**: Update `frontend/README.md` and `backend/README.md`.

---

## 9. Testing & Acceptance Criteria

- **Automated Backend Tests (`pytest`)**:
  - `GET /`, `GET /health`, `GET /ready` return `200` and expected schemas.
  - `OPTIONS` preflight and `GET /health` with `Origin: http://localhost:5173` return `Access-Control-Allow-Origin: http://localhost:5173` and `Access-Control-Expose-Headers: X-Correlation-ID`.
- **Automated Frontend Tests (`vitest`)**:
  - `apiRequest` parses `200` JSON responses cleanly.
  - `apiRequest` normalizes backend `ErrorResponse` (`code`, `message`, `correlation_id`, `details`).
  - `apiRequest` handles `503` readiness, `AbortController` timeout, and network `TypeError`.
- **End-to-End Local Verification**:
  - Run backend (`uvicorn app.main:app --port 8000`) and frontend (`npm run dev` on `:5173`) simultaneously.
  - Confirm `OverviewPage` displays live backend status when backend is running, transitions cleanly to `unavailable` when backend is stopped, and recovers on retry with zero CORS or console errors.
  - Run `npm run typecheck`, `npm run build`, and `python -m compileall -q app`.

---

## 10. Potential Risks & Compatibility Concerns

- **Origin Mismatch (`localhost` vs `127.0.0.1`)**: Accessing the frontend at `http://127.0.0.1:5173` while `CORS_ORIGINS` only lists `http://localhost:5173` will trigger a CORS block. Mitigate by documenting both origins in `backend/.env.example` for local dev.
- **`VITE_API_BASE_URL` Path Mismatch**: Existing `frontend/.env.example` includes `/api/v1`. Updating it to the service origin (`http://localhost:8000`) avoids double-prefixing or failing on root-level `/health` and `/ready`.
- **React 19 StrictMode Double-Effect**: In development, React `StrictMode` mounts/unmounts effects twice; `useSystemHealth` must use an `AbortController` in `useEffect` cleanup so aborted dev requests are ignored rather than surfaced as errors.

---

## 11. Definition of Done (WP-05)

- [ ] `frontend/src/config/env.ts` validates and exposes `VITE_API_BASE_URL` and timeout settings.
- [ ] `frontend/src/lib/apiClient.ts` handles typed JSON requests, timeouts, network errors, and `ErrorResponse` normalization.
- [ ] Backend `CORSMiddleware` exposes `X-Correlation-ID` to the configured frontend origin.
- [ ] Frontend integrates live `/health` and `/ready` checks with loading, ready, unavailable, and error states while preserving the existing Overview dashboard, theme, and routing.
- [ ] Automated backend (`pytest`) and frontend (`vitest`) integration tests pass alongside `npm run typecheck` and `npm run build`.
- [ ] `frontend/README.md`, `backend/README.md`, and `.env.example` files are updated with accurate instructions and no secrets are committed.
