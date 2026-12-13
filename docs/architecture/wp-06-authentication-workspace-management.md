# RootCause AI – Milestone 01 – WP-06
## Authentication & Workspace Management — Finalized Architecture & Implementation Plan

> **Status**: Stage 2 Finalized Plan (Awaiting Approval to Begin WP-06.1)  
> **Baseline Checkpoint**: `main` @ `cc931b3` (WP-01 through WP-05 complete, working tree clean)  
> **Scope**: Multi-user invite-only authentication, role-based access control (RBAC), workspace management, and strict multi-tenant data isolation.

---

## 1. Current Architecture Assessment (Verified)

### Frontend (`frontend/`)
- **Stack**: React `19.3.1`, TypeScript `7.0.2` (strict mode in `tsconfig.app.json` and `tsconfig.node.json`), Vite `8.4.2`, Tailwind CSS `4.3.5`, `react-router-dom` `7.18.7`, `lucide-react` `1.91.0`, `vitest` `5.1.2`.
- **Application Shell**:
  - `src/app/App.tsx` wraps `<BrowserRouter>` and `<AppRouter />` inside `<ErrorBoundary>` and `<ThemeProvider>`.
  - `src/app/router.tsx` mounts `<DashboardLayout />` with 8 module routes (`/overview` -> `OverviewPage`, 7 routes -> `ModulePlaceholderPage`, `*` -> `NotFoundPage`). No route guards or auth pages exist yet.
  - `src/components/layout/Header.tsx` displays a static user profile chip (`Alex Morgan · Controls Lead`).
  - `src/lib/apiClient.ts` provides a native-`fetch` client (`apiRequest`, `apiClient`) with `AbortController` timeouts, `X-Correlation-ID` extraction, and `ApiClientError` normalization; `src/config/env.ts` exposes `VITE_API_BASE_URL` (backend service origin).
  - `src/components/ui/` provides `Badge`, `Button`, `Card`, `EmptyState`, `ErrorBoundary`, `ErrorState`, and `LoadingState`.

### Backend (`backend/`)
- **Stack**: Python `3.13.5`, FastAPI `0.168.0`, Pydantic Settings `2.16.4`, Uvicorn `0.56.0`, SQLAlchemy `2.1.10` (sync), Psycopg `3.3.10`, Alembic `1.20.1`, `pytest` `8.4.2`, `httpx` `0.29.0`.
- **Middleware & Routing**:
  - `app/main.py` configures `CORSMiddleware` (`allow_origins=settings.CORS_ORIGINS`, `allow_credentials=True`, `expose_headers=["X-Correlation-ID"]`) and `RequestContextMiddleware` (assigns/propagates `X-Correlation-ID`).
  - `app/core/exceptions.py` defines `AppException` (`BadRequestException`, `NotFoundException`, `ConflictException`, `DatabaseUnavailableException`) mapped to `ErrorResponse` (`{ "error": { "code", "message", "correlation_id", "details"? } }`).
  - `app/api/v1/router.py` is mounted at `/api/v1` and currently has no feature routes.
- **Database (`backend/app/db/` & `backend/app/models/`)**:
  - Synchronous SQLAlchemy 2.x `Engine` (`app/db/engine.py`) with Neon pooling (`pool_pre_ping=True`, `pool_size=5`, `max_overflow=10`, `pool_recycle=300`) and SSL enforcement.
  - Request-scoped `get_db()` dependency (`app/db/session.py`) with explicit commit conventions (`transactional_session`).
  - `Base(DeclarativeBase)` with `NAMING_CONVENTION` (`ix_`, `uq_`, `ck_`, `fk_`, `pk_`), `UUIDPrimaryKeyMixin`, and `TimestampMixin` (`DateTime(timezone=True)` UTC) in `app/models/base.py`.
  - Alembic initialized in `backend/alembic/` (`versions/` currently empty).

---

## 2. Final Authentication Architecture

### Chosen Approach: **Application-Managed Authentication**
Evaluated against external OIDC/IdP (Auth0/Okta/Keycloak) and managed auth services (Clerk/Firebase/Supabase). Application-managed authentication is retained because it provides direct control over invite-only onboarding, mandatory first-login password rotation, workspace RBAC, immediate session revocation, and zero vendor lock-in or per-MAU cost, while remaining extensible to OIDC SSO later.

### Core Mechanisms
1. **Password Hashing**: **Argon2id** (`pwdlib[argon2]` / `argon2-cffi`) with constant-time verification and automatic rehash-on-login if parameters are upgraded. Only the Argon2id hash is ever stored.
2. **Short-Lived JWT Access Tokens**:
   - Signed JWT (`PyJWT`, `HS256` with `JWT_SECRET_KEY` `SecretStr`, **15-minute TTL**).
   - Claims: `sub` (`user_id`), `sid` (`session_id`), `iat`, `exp`, `type: "access"`.
   - Sent in `Authorization: Bearer <token>`.
   - **Frontend Storage Rule**: Held **only in React memory** (never in `localStorage` or `sessionStorage`).
3. **Opaque Refresh Tokens & Stateful DB Sessions**:
   - Cryptographically random opaque token (`secrets.token_urlsafe(48)`), **7-day TTL** (configurable).
   - Stored in `auth_sessions` **exclusively as a SHA-256 hash** (`refresh_token_hash`), grouped by `family_id`.
   - Delivered in an **`HttpOnly` cookie** scoped to `/api/v1/auth` (never stored in `localStorage` or readable by JS).
   - **Rotation & Reuse Detection**: Every `POST /api/v1/auth/refresh` issues a new refresh token, marks the old `auth_sessions` row rotated/revoked, and checks for replay. If a previously rotated/revoked refresh token is presented again, the **entire `family_id` session chain is immediately revoked** and `401` is returned.
4. **Session Revocation**:
   - `POST /api/v1/auth/logout` revokes the current `auth_sessions` row and clears the cookie.
   - `POST /api/v1/auth/logout-all`, password change, password reset, and user deactivation revoke **all** active `auth_sessions` for that user.
5. **Single-Use Hashed Password-Reset Tokens**:
   - `POST /api/v1/auth/forgot-password` generates `secrets.token_urlsafe(32)`, stores its SHA-256 hash in `password_reset_tokens` (**30-minute TTL**), and dispatches via an abstract `EmailSender` (safe dev-log sink when no provider is configured; never returned in HTTP responses). Always returns `200 OK` to prevent user enumeration.
6. **Mandatory First-Login Password Change**:
   - Newly provisioned accounts have `must_change_password=True`.
   - On login, the backend returns `must_change_password: true` (along with the access token and refresh cookie), but `get_current_active_user` **blocks all non-password-change endpoints** (`403 Forbidden`, `code="PASSWORD_CHANGE_REQUIRED"`) until `POST /api/v1/auth/change-password` succeeds, sets `must_change_password=False`, and rotates/refreshes the session.

### Cookie Configuration (Local Dev vs. Google Cloud Run) & CSRF Protection
| Environment | `HttpOnly` | `Secure` | `SameSite` | `Path` | Notes |
| --- | :---: | :---: | :---: | :---: | --- |
| **Local Development (`http://localhost:5173` -> `http://localhost:8000`)** | `True` | `False` | `"lax"` | `/api/v1/auth` | Same-site (`localhost` across ports shares site); `Secure=False` required over HTTP. |
| **Cloud Run (Same Custom Domain / Reverse Proxy)** *(Recommended)* | `True` | `True` | `"lax"` | `/api/v1/auth` | Frontend and `/api/*` share one HTTPS origin/site. |
| **Cloud Run (Separate `.run.app` Subdomains)** | `True` | `True` | `"none"` | `/api/v1/auth` | Configurable via `COOKIE_SAMESITE` / `COOKIE_SECURE` settings if cross-site XHR is required. |

- **CSRF & CORS Protections**:
  - Refresh & logout are `POST`-only (never `GET`).
  - `CORSMiddleware` enforces explicit `CORS_ORIGINS` (never `*` with `allow_credentials=True`).
  - Frontend sends a custom header (e.g., `X-Requested-With: RootCauseUI`) on cookie-authenticated `POST /auth/refresh` and `POST /auth/logout` requests, and backend validates `Origin` (when present) against `CORS_ORIGINS`.

---

## 3. Exact Role and Permission Matrix

### Strict Separation: Platform Role vs. Workspace Role
- **Platform Role (`users.is_super_admin: bool`, default `False`)**:
  - **Super Admin** is strictly a platform operator.
- **Workspace Roles (`workspace_memberships.role`: `workspace_admin | analyst | reviewer`)**:
  - Assigned per workspace. A user can hold different roles in different workspaces.

> **CONFIRMED SECURITY REQUIREMENT — SUPER ADMIN RESTRICTIONS (ABSOLUTE BOUNDARY)**  
> Super Admin must **NEVER** have automatic access to workspace financial records (invoices, purchase orders, receipts, payments, financial transactions, discrepancies/exceptions, investigation details, financial reports, or workspace financial documents).  
> - Super Admin must **not** receive implicit access through a platform role, elevated DB privilege, API dependency, or administrative bypass.  
> - If a Super Admin is explicitly added to a workspace as a member, they may access that workspace **only** through that explicitly assigned `WorkspaceMembership` and its workspace role.

| Capability | Super Admin (Platform) | Workspace Admin | Analyst | Reviewer |
| --- | :---: | :---: | :---: | :---: |
| Create/manage platform user accounts & initial passwords | **Yes** | No | No | No |
| Create/suspend/reactivate workspaces (platform lifecycle) | **Yes** | No | No | No |
| Manage platform-level settings & security operations | **Yes** | No | No | No |
| View platform-level security audit events | **Yes** | No | No | No |
| Access workspace financial records without explicit membership | **NEVER** | N/A | N/A | N/A |
| Update/deactivate **own** workspace | Platform status only | **Yes** | No | No |
| Invite members, revoke/resend invitations (own workspace) | Only if explicit `workspace_admin` | **Yes** | No | No |
| Assign/change member roles & remove members (own workspace) | Only if explicit `workspace_admin` | **Yes** | No | No |
| View workspace members & workspace security audit logs | Only if explicit `workspace_admin` | **Yes** | Basic list only | Basic list only |
| *Future*: Data Imports & Policy Centre configuration | Only if explicit member | **Yes** | **Yes** | No |
| *Future*: Triage Exceptions & conduct Investigations | Only if explicit member | **Yes** | **Yes** | Review/comment |
| *Future*: Sign off Investigations & export Financial Reports | Only if explicit member | **Yes** | No | **Yes** |

**Workspace Admin Restrictions**:
- Cannot create `Super Admin` accounts or toggle `is_super_admin`.
- Cannot change platform-level settings or view global users/audit logs.
- Cannot access another workspace without an active `WorkspaceMembership`.
- Cannot demote or remove the **last active `workspace_admin`** in an active workspace (`409 Conflict`, `LAST_ADMIN_REQUIRED`).

---

## 4. Confirmed Onboarding Workflow (Invite-Only, No Public Registration)

> **CONFIRMED REQUIREMENT — NO PUBLIC SELF-REGISTRATION**  
> Public self-registration is **disabled**. There is no `POST /api/v1/auth/register` endpoint and no `/register` frontend route.

1. **Account Creation by Super Admin**:
   - Super Admin calls `POST /api/v1/admin/users` supplying `username`, `email`, `full_name`, and either an explicit initial password or a flag to securely generate one (`secrets.token_urlsafe(16)`).
   - Only the **Argon2id hash** is persisted in `users.password_hash`; `must_change_password` is set to `True`.
   - Optionally, Super Admin assigns an initial `(workspace_id, role)` during creation, which creates the `workspace_memberships` row.
   - Any temporary generated password is returned **once** to the Super Admin over TLS in the creation response (never logged or stored in plaintext).
2. **Workspace Invitations (Within an Existing Workspace)**:
   - A `Workspace Admin` can invite a user by email (`POST /api/v1/workspaces/{workspace_id}/invitations`) with a workspace role (`workspace_admin | analyst | reviewer` — never `super_admin`).
   - Invitation token is stored as a SHA-256 hash in `workspace_invitations` with a **7-day expiry**.
   - An authenticated user whose verified email matches `invited_email` accepts the invitation (`POST /api/v1/workspaces/invitations/accept`), creating an active `workspace_memberships` row.
3. **Mandatory First-Login Password Change**:
   - User signs in via `POST /api/v1/auth/login` (using `username` or `email` + initial password).
   - Because `must_change_password=True`, the frontend routes them to `/change-password` and the backend blocks all workspace/admin endpoints (`403 PASSWORD_CHANGE_REQUIRED`) until `POST /api/v1/auth/change-password` completes.

---

## 5. Workspace & Multi-Tenancy Architecture

- **Tenant Model**: `workspaces` is the primary tenant boundary. Users connect to workspaces via `workspace_memberships`.
- **Workspace Switching**:
  - Frontend lists the user's active memberships (`GET /api/v1/workspaces`), tracks `activeWorkspaceId`, and attaches `X-Workspace-ID: <uuid>` on workspace-scoped requests.
- **Backend Enforcement (Zero Client Trust)**:
  1. `get_current_user`: Validates JWT access token, active `User`, and non-revoked `AuthSession`.
  2. `get_current_active_user`: Enforces `must_change_password == False` (blocks all business/admin routes until initial password is changed).
  3. `get_workspace_context`: Resolves `workspace_id` from path or `X-Workspace-ID` (rejecting mismatches with `400`). Queries `Workspace` + `WorkspaceMembership` for `(user.id, workspace_id)`. Returns `403 WORKSPACE_ACCESS_DENIED` if not an active member (even if `user.is_super_admin == True`!) and `403 WORKSPACE_INACTIVE` if workspace is deactivated. Returns `WorkspaceContext(user, workspace, membership)`.
  4. `require_workspace_roles(*roles)`: Wraps `get_workspace_context` and checks `ctx.membership.role in roles`.
  5. `require_super_admin`: Wraps `get_current_active_user` and checks `user.is_super_admin is True` — **used exclusively on `/api/v1/admin/*` platform routes, never on financial routes**.
- **Future Financial Repository Rule**: Every financial/investigation repository method **must** require `workspace_id: UUID` obtained from `WorkspaceContext` and apply `.where(Model.workspace_id == workspace_id)` on every read and write.

---

## 6. Database Schema Proposal (PostgreSQL + SQLAlchemy 2.x + Alembic)

All 7 tables inherit `Base`, `UUIDPrimaryKeyMixin` (`id: UUID`), and `TimestampMixin` (`created_at`, `updated_at` UTC), using `NAMING_CONVENTION` (`ix_`, `uq_`, `ck_`, `fk_`, `pk_`).

| Entity | Purpose | Key Columns | Constraints & Indexes | Retention / Deletion |
| --- | --- | --- | --- | --- |
| **`users`** | Platform user accounts | `username`, `email`, `full_name`, `password_hash`, `is_active`, `is_super_admin`, `must_change_password`, `password_changed_at`, `last_login_at` | `uq_users_username`, `uq_users_email`, `ix_users_is_active` | Soft-deactivate (`is_active=False`); never hard-delete once referenced by audit logs |
| **`workspaces`** | Tenant boundary | `name`, `slug`, `is_active`, `deactivated_at`, `created_by_user_id` (FK -> `users.id`) | `uq_workspaces_slug`, `ix_workspaces_is_active` | Soft-deactivate (`is_active=False`); preserve financial/audit integrity |
| **`workspace_memberships`** | User-to-workspace role link | `workspace_id` (FK -> `workspaces.id`), `user_id` (FK -> `users.id`), `role` (`workspace_admin`/`analyst`/`reviewer`), `is_active` | `uq_workspace_memberships_workspace_id_user_id`, `ix_workspace_memberships_user_id`, `ix_workspace_memberships_workspace_id` | Deactivate/remove with last-admin check in service layer |
| **`workspace_invitations`** | Workspace invites | `workspace_id` (FK), `invited_email`, `role`, `token_hash`, `invited_by_user_id` (FK -> `users.id`), `expires_at`, `accepted_at`, `revoked_at` | `uq_workspace_invitations_token_hash`, `ix_workspace_invitations_workspace_id_invited_email`, `ix_workspace_invitations_expires_at` | Retain accepted/revoked rows for audit; 7-day expiry |
| **`auth_sessions`** | Refresh token sessions | `user_id` (FK -> `users.id`), `refresh_token_hash`, `family_id`, `expires_at`, `revoked_at`, `rotated_at`, `last_used_at`, `user_agent`, `ip_address` | `uq_auth_sessions_refresh_token_hash`, `ix_auth_sessions_user_id`, `ix_auth_sessions_family_id`, `ix_auth_sessions_expires_at` | Revoke on logout/reuse/reset/deactivation; prune expired rows periodically |
| **`password_reset_tokens`** | Single-use password reset | `user_id` (FK -> `users.id`), `token_hash`, `expires_at`, `used_at` | `uq_password_reset_tokens_token_hash`, `ix_password_reset_tokens_user_id` | Single-use (`used_at`); 30-min TTL |
| **`security_audit_logs`** | Immutable security trail | `actor_user_id` (nullable FK -> `users.id`), `workspace_id` (nullable FK -> `workspaces.id`), `event_type`, `target_type`, `target_id`, `metadata_json`, `correlation_id`, `ip_address` | `ix_security_audit_logs_workspace_id`, `ix_security_audit_logs_actor_user_id`, `ix_security_audit_logs_event_type`, `ix_security_audit_logs_created_at` | Append-only; no cascade delete |

---

## 7. API Endpoint Proposal (`/api/v1`)

### Auth (`/api/v1/auth`)
- `POST /auth/login` — authenticate with `username` or `email` + `password`; sets `HttpOnly` refresh cookie, returns `access_token`, `must_change_password`, and user summary.
- `POST /auth/refresh` — rotates `HttpOnly` refresh cookie; returns fresh `access_token`.
- `POST /auth/logout` — revokes current session and clears refresh cookie.
- `POST /auth/logout-all` — revokes all active sessions for current user.
- `POST /auth/change-password` — changes password (mandatory on first login or voluntary), clears `must_change_password`, revokes other sessions.
- `GET /auth/me` — returns current user profile and active `workspace_memberships`.
- `POST /auth/forgot-password` — issues hashed single-use reset token (generic `200 OK`).
- `POST /auth/reset-password` — validates reset token, updates Argon2id hash, revokes all sessions.

### Workspaces, Memberships & Invitations (`/api/v1/workspaces`)
- `GET /workspaces` — list active workspaces for current user.
- `GET /workspaces/{workspace_id}` — workspace details (requires active membership).
- `PATCH /workspaces/{workspace_id}` — update workspace name (requires `workspace_admin`).
- `GET /workspaces/{workspace_id}/members` — list members (requires active membership).
- `PATCH /workspaces/{workspace_id}/members/{member_id}` — update member role (requires `workspace_admin`; last-admin protected).
- `DELETE /workspaces/{workspace_id}/members/{member_id}` — remove/deactivate member (requires `workspace_admin`; last-admin protected).
- `GET /workspaces/{workspace_id}/invitations` — list invitations (requires `workspace_admin`).
- `POST /workspaces/{workspace_id}/invitations` — create invitation (requires `workspace_admin`).
- `DELETE /workspaces/{workspace_id}/invitations/{invitation_id}` — revoke invitation (requires `workspace_admin`).
- `POST /workspaces/invitations/accept` — accept invitation matching authenticated user's email.

### Platform Administration (`/api/v1/admin`) — `require_super_admin` ONLY
- `GET /admin/users` — list platform users.
- `POST /admin/users` — Super Admin creates user account (with initial password + optional initial workspace assignment).
- `PATCH /admin/users/{user_id}/status` — activate/deactivate user (revokes active sessions on deactivation).
- `GET /admin/workspaces` — list platform workspaces (metadata & status only; **no financial data**).
- `POST /admin/workspaces` — Super Admin creates a workspace.
- `PATCH /admin/workspaces/{workspace_id}/status` — suspend/reactivate workspace.
- `GET /admin/audit-logs` — query platform-level security audit logs.

---

## 8. Frontend Page & Component Architecture

- **Auth State (`src/app/AuthContext.tsx`, `src/hooks/useAuth.ts`)**:
  - Holds `user`, `accessToken` (in memory only), `memberships`, `activeWorkspaceId`, `mustChangePassword`, and `authStatus` (`initializing | authenticated | unauthenticated`).
  - Runs silent `POST /api/v1/auth/refresh` once on boot (StrictMode-safe with `AbortController` / ref guard).
  - `apiClient` attaches `Authorization: Bearer <token>` and `X-Workspace-ID`, handles `401` with single-flight refresh retry, and routes to `/login` on session expiration.
- **Public Auth Routes** (clean centered layout matching light/dark theme):
  - `/login`, `/forgot-password`, `/reset-password` (no `/register` route).
- **Mandatory First-Login Route**:
  - `/change-password` — shown when `mustChangePassword === true`; blocks dashboard navigation until completed.
- **Protected Dashboard Routes (`ProtectedRoute`)**:
  - Wraps `DashboardLayout` and existing `OverviewPage` (preserving mock financial data and layout).
  - `/accept-invitation` — authenticated invitation acceptance view.
  - **Workspace Switcher** in `Sidebar` / `Header` + **User Profile Menu** with role badge and **Logout** in `Header`.
  - **Administration (`/administration`)**: Workspace Settings, Member Management, Role Assignment, and Invitations for `workspace_admin`; Platform Users, Platform Workspaces, and Security Audit Logs tab visible only when `user.is_super_admin`.
  - **Unauthorized (`403`) & Session-Expired States**: Built with existing `ErrorState`, `EmptyState`, `LoadingState`, and `Button` primitives.

---

## 9. Security Boundaries & Threat Scenarios

- **Super Admin Financial Data Bypass**: Blocked by design—`require_super_admin` is never accepted on workspace financial routes, and `get_workspace_context` strictly requires an active `WorkspaceMembership`.
- **Privilege Escalation**: `workspace_admin` cannot create `Super Admin` accounts, cannot set `is_super_admin`, and cannot assign roles outside `{workspace_admin, analyst, reviewer}`.
- **Token Theft**: Access tokens live only in JS memory (`15m` TTL); refresh tokens live only in `HttpOnly` cookies and SHA-256 hashed DB rows with rotation + reuse-detection family revocation.
- **Cross-Tenant IDOR / Header Tampering**: Client-supplied `X-Workspace-ID` or path `workspace_id` is always verified against `workspace_memberships` in PostgreSQL.
- **Error & Enumeration Safety**: Login returns generic `401`; forgot-password returns generic `200`; `403` on unauthorized workspaces prevents workspace ID enumeration.

---

## 10. Ordered Six-Work-Package Implementation Sequence

### WP-06.1 — Auth & Workspace DB Schema + Alembic Migrations
- **Objective**: Implement the foundational database entities, relationships, constraints, indexes, and version-controlled migrations.
- **Scope**: Create SQLAlchemy 2.x models (`users`, `workspaces`, `workspace_memberships`, `workspace_invitations`, `auth_sessions`, `password_reset_tokens`, `security_audit_logs`) and generate/verify the Alembic migration.
- **Dependencies**: WP-04 (`Base`, `UUIDPrimaryKeyMixin`, `TimestampMixin`, Alembic).
- **Expected Files/Modules**: `backend/app/models/{user,workspace,membership,invitation,auth_session,password_reset,audit_log,__init__}.py`, `backend/alembic/env.py` (ensure model imports), `backend/alembic/versions/<rev>_auth_and_workspaces.py`.
- **API/Database Changes**: Adds the 7 core tables, FKs, unique constraints, and indexes to PostgreSQL via Alembic.
- **Security Requirements**: `password_hash`, `refresh_token_hash`, `token_hash` columns only; no plaintext secrets; immutable `security_audit_logs`.
- **Automated Tests**: `tests/backend/test_models_and_migrations.py` verifying unique email/username/slug/membership constraints, FKs, `alembic upgrade head`, `alembic downgrade base`, and re-upgrade on an isolated PostgreSQL database/branch.
- **Acceptance Criteria**: All 7 models map cleanly; constraints follow `NAMING_CONVENTION`; `upgrade`/`downgrade` succeed cleanly.
- **Definition of Done**: Migration verified on isolated Postgres; `compileall` and pytest pass; no app code or secrets leaked.

### WP-06.2 — Security Core, Argon2id Hashing & JWT/Session Services
- **Objective**: Implement password hashing, password verification, JWT access-token services, opaque refresh-token management, session rotation, revocation, and password-reset token services.
- **Scope**: Add `pwdlib[argon2]` (or `argon2-cffi`) and `PyJWT`; extend `Settings` (`JWT_SECRET_KEY`, TTLs, cookie flags); build repositories and `AuthService` / `TokenService`.
- **Dependencies**: WP-06.1.
- **Expected Files/Modules**: `backend/requirements/base.txt`, `backend/app/core/config.py`, `backend/app/core/security.py`, `backend/app/repositories/{user,session,password_reset,audit}_repo.py`, `backend/app/services/{auth,email}_service.py`.
- **API/Database Changes**: None (internal security/service layer only); `Settings` requires `JWT_SECRET_KEY` (`SecretStr`, min 32 chars in non-test/dev or validated).
- **Security Requirements**: Argon2id hashing; constant-time comparisons; SHA-256 hashing of refresh & reset tokens; refresh rotation + reuse detection revoking `family_id`.
- **Automated Tests**: Unit/service tests for Argon2id hash/verify, JWT expiry/tamper rejection, refresh rotation, reuse-detection family revocation, session revocation, and reset token expiry/single-use.
- **Acceptance Criteria**: All security primitives and service flows pass pytest with zero plaintext token/password storage.
- **Definition of Done**: `pytest` security unit suite passes; `SecretStr` masks `JWT_SECRET_KEY` in logs/repr.

### WP-06.3 — Auth Endpoints & FastAPI Isolation Dependencies
- **Objective**: Implement authentication endpoints, current-user dependencies, authentication validation, workspace-context resolution, and backend authorization foundations.
- **Scope**: Add `/api/v1/auth/*` routes, `HttpOnly` cookie handling, `UnauthorizedException` (`401`) / `ForbiddenException` (`403`), and `app/api/deps.py` (`get_current_user`, `get_current_active_user`, `get_workspace_context`, `require_workspace_roles`, `require_super_admin`).
- **Dependencies**: WP-06.2.
- **Expected Files/Modules**: `backend/app/core/exceptions.py`, `backend/app/schemas/auth.py`, `backend/app/api/deps.py`, `backend/app/api/v1/auth.py`, `backend/app/api/v1/router.py`.
- **API/Database Changes**: Exposes `/api/v1/auth/{login,refresh,logout,logout-all,change-password,me,forgot-password,reset-password}` and writes `security_audit_logs` on auth events.
- **Security Requirements**: No `/auth/register`; `must_change_password=True` blocked from all non-change-password endpoints; `get_workspace_context` denies `Super Admin` without explicit `WorkspaceMembership`; cookie flags + CSRF origin check.
- **Automated Tests**: `tests/backend/test_auth_endpoints.py` testing login, invalid credentials, `must_change_password` enforcement, first-login password change, refresh cookie rotation/reuse, logout revocation, forgot/reset password, and `get_workspace_context` isolation.
- **Acceptance Criteria**: Auth lifecycle works end-to-end; expired/revoked tokens return `401` `ErrorResponse`; unverified workspace access returns `403`.
- **Definition of Done**: All auth & dependency pytest cases pass; existing `/`, `/health`, `/ready` unaffected.

### WP-06.4 — Workspace, Membership, Invitation & Platform Admin APIs
- **Objective**: Implement workspace management, membership management, invitations, role assignments, and platform-level administration APIs.
- **Scope**: Build workspace, invitation, and platform admin schemas, repositories, services, and `/api/v1/workspaces/*` + `/api/v1/admin/*` routers.
- **Dependencies**: WP-06.3.
- **Expected Files/Modules**: `backend/app/schemas/{workspace,admin}.py`, `backend/app/repositories/{workspace,membership,invitation}_repo.py`, `backend/app/services/{workspace,invitation,admin}_service.py`, `backend/app/api/v1/{workspaces,admin}.py`, `backend/app/api/v1/router.py`.
- **API/Database Changes**: Exposes workspace, member, invitation, and `/api/v1/admin/{users,workspaces,audit-logs}` endpoints; records audit events for user creation, role changes, invites, and workspace status changes.
- **Security Requirements**: `Super Admin` cannot access workspace financial/member data without explicit membership; `Workspace Admin` cannot create `Super Admin` or call `/admin/*`; last-admin protection (`409`); invitation email-match & 7-day expiry checks.
- **Automated Tests**: `tests/backend/test_workspaces_and_rbac.py` with 2+ workspaces and all 4 roles testing RBAC matrix, cross-workspace denial, Super Admin financial/workspace denial without membership, Workspace Admin platform denial, privilege escalation attempts, and last-admin protection.
- **Acceptance Criteria**: Every negative security test and RBAC rule passes at the API/backend layer.
- **Definition of Done**: Full backend pytest suite passes; OpenAPI docs reflect `/api/v1/*` routes cleanly without exposing secrets.

### WP-06.5 — Frontend Auth, Protected Routes & Workspace Switcher
- **Objective**: Implement login, first-login password change, password reset, authentication state, protected routes, logout, and workspace switching.
- **Scope**: Build `AuthContext`, update `apiClient` (Bearer token, `X-Workspace-ID`, `401` single-flight refresh), add auth pages (`/login`, `/change-password`, `/forgot-password`, `/reset-password`, `/accept-invitation`), `ProtectedRoute`, Workspace Switcher, and Header profile/logout menu.
- **Dependencies**: WP-06.4.
- **Expected Files/Modules**: `frontend/src/types/{auth,workspace}.ts`, `frontend/src/lib/{apiClient,authApi,workspaceApi}.ts`, `frontend/src/app/{AuthContext,router}.tsx`, `frontend/src/hooks/useAuth.ts`, `frontend/src/components/auth/ProtectedRoute.tsx`, `frontend/src/components/layout/{Header,Sidebar,WorkspaceSwitcher}.tsx`, `frontend/src/pages/auth/*`.
- **API/Database Changes**: None (consumes WP-06.3 and WP-06.4 endpoints with `credentials: 'include'` on auth cookie calls).
- **Security Requirements**: No `/register` page; access & refresh tokens never stored in `localStorage`; StrictMode-safe boot refresh; mandatory redirect to `/change-password` when `mustChangePassword` is true.
- **Automated Tests**: Vitest tests for `AuthContext`, `apiClient` `401` refresh/retry, `X-Workspace-ID` injection, and `ProtectedRoute` redirects/session-expired states.
- **Acceptance Criteria**: Users can log in, change initial password, switch workspaces, refresh silently, and log out while preserving Overview dashboard mock data and theme support.
- **Definition of Done**: `vitest`, `tsc -b --noEmit`, and `vite build` pass; live login/switch/logout verified in browser.

### WP-06.6 — Administration UI, Multi-Tenant Security Suite & Checkpoint
- **Objective**: Implement administration interfaces, complete multi-tenant security tests, final review, independent audit, and GitHub checkpoint.
- **Scope**: Build Workspace Administration UI (settings, members, role assignment, invitations) and Platform Super Admin UI (user creation, workspace management, security audit log viewer) under `/administration`; expand end-to-end multi-tenant & negative security test coverage; update `README.md` files; perform final review, audit, and GitHub checkpoint.
- **Dependencies**: WP-06.5.
- **Expected Files/Modules**: `frontend/src/pages/AdministrationPage.tsx`, `frontend/src/features/admin/*`, `tests/backend/test_security_isolation.py`, `frontend/README.md`, `backend/README.md`.
- **API/Database Changes**: None.
- **Security Requirements**: Role-gated UI controls backed by strict backend `403` enforcement; negative tests proving Super Admin cannot access any workspace financial resource without explicit membership.
- **Automated Tests**: Complete multi-tenant backend pytest suite (all 17 scenarios in §11), frontend Vitest suite, TypeScript typecheck, production build, and live browser verification across multiple roles/workspaces.
- **Acceptance Criteria**: All automated tests, security checks, and browser flows pass with zero secret leaks or regressions.
- **Definition of Done**: Independent audit passes, clean `git status`, committed and pushed to `origin/main`.

---

## 11. Testing & Acceptance Criteria

Every scenario below must be verified via **backend automated tests (`pytest`)** enforcing real HTTP/DB authorization (never relying on frontend visibility):

1. **No public registration**: `POST /api/v1/auth/register` does not exist (`404`/`405`).
2. **Super Admin account creation**: `POST /api/v1/admin/users` creates user with Argon2id hash and `must_change_password=True`; non-Super-Admin callers receive `403`.
3. **First-login password change**: User with `must_change_password=True` is blocked (`403 PASSWORD_CHANGE_REQUIRED`) on workspace/admin endpoints until `/auth/change-password` succeeds.
4. **Password hashing & verification**: Argon2id hash stored; plaintext never persisted or logged.
5. **Invalid credentials**: Wrong password or unknown username/email returns uniform `401` without user enumeration.
6. **Refresh-token rotation & reuse detection**: Refresh rotates token; replaying a rotated token revokes the entire `family_id` session chain and returns `401`.
7. **Session revocation**: `/auth/logout` and `/auth/logout-all` invalidate refresh tokens immediately.
8. **Password reset**: Single-use hashed reset token works once, expires after TTL, and revokes existing sessions.
9. **Role escalation prevention**: `Workspace Admin` cannot create `Super Admin`, set `is_super_admin=True`, or assign invalid roles.
10. **Workspace membership checks**: Active membership required for all workspace endpoints.
11. **Super Admin financial access denial without explicit membership**: Calling workspace-scoped or future financial/test-protected endpoints as `Super Admin` without a `WorkspaceMembership` returns `403 Forbidden`.
12. **Workspace Admin platform privilege denial**: `Workspace Admin` calling `/api/v1/admin/*` receives `403 Forbidden`.
13. **Cross-workspace data access denial**: User in Workspace A requesting Workspace B resources receives `403 Forbidden`.
14. **Direct API access attempts**: Unauthenticated requests to protected endpoints return `401 Unauthorized`.
15. **Manipulated workspace IDs**: Tampering with `X-Workspace-ID` or path `workspace_id` (including mismatched path vs header) is rejected (`400`/`403`).
16. **Inactive users & workspaces**: Deactivated users (`401`/`403`) and deactivated workspaces (`403`) are blocked immediately.
17. **Last-admin protection**: Demoting or removing the last active `workspace_admin` returns `409 Conflict`.

---

## 12. Risks, Assumptions & Unresolved Technical Decisions

1. **Email Provider Selection**: Password reset and invitation emails require an outbound provider (e.g., Resend, Postmark, SendGrid, or SMTP) for staging/production. WP-06.2 will define an abstract `EmailSender` with a safe development log sink until the provider is chosen.
2. **Cross-Origin Refresh Cookies on Cloud Run**: If frontend and backend are hosted on separate `.run.app` origins rather than behind a single custom domain/proxy, `SameSite=Lax` cookies will not be sent on cross-site XHR; `COOKIE_SAMESITE` and `COOKIE_SECURE` will be configurable via `Settings` to support both topologies.
3. **Login Rate Limiting**: Brute-force protection on `/auth/login` and `/auth/forgot-password` (application-level sliding window vs. Cloud Armor/WAF) should be confirmed before WP-06.3.
4. **Alembic Test Database Target**: WP-06.1 migration `upgrade`/`downgrade` tests should run against a dedicated Neon test branch or local PostgreSQL instance—never against the primary application database.

---

## 13. Explicit Out-of-Scope Items

- Public self-registration (`/register` or `POST /auth/register`).
- External OAuth2 / OIDC / SAML SSO login and MFA (TOTP / WebAuthn).
- Financial domain tables and APIs (`data_imports`, `transactions`, `exceptions`, `investigations`, `policies`, `reports`).
- Redesigning the existing `OverviewPage` financial dashboard, mock data, or theme system.
