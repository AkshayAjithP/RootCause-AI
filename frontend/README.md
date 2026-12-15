# Frontend (`frontend/`)

React + TypeScript + Vite + Tailwind CSS single-page application for RootCause AI.

## Folder Structure

```text
frontend/
├── public/            # Static assets served directly by Vite
├── src/
│   ├── app/           # Application shell, root App component, router, and providers
│   ├── assets/        # Bundled images, icons, and media assets
│   ├── components/    # Shared, reusable UI components
│   ├── config/        # Typed runtime configuration (reads from import.meta.env)
│   ├── features/      # Feature-scoped modules (components, hooks, API, types per domain)
│   ├── hooks/         # Shared custom React hooks
│   ├── lib/           # API client, utilities, and third-party wrappers
│   ├── pages/         # Route-level page components
│   ├── styles/        # Global stylesheets and Tailwind CSS entry
│   ├── types/         # Shared TypeScript interfaces and types
│   ├── main.tsx       # Application entry point
│   └── vite-env.d.ts  # Vite client type definitions
├── .env.example       # Documented public Vite environment variables
├── index.html         # HTML entry template
├── package.json       # Frontend dependencies and scripts
├── tsconfig.json      # Root TypeScript project references
├── tsconfig.app.json  # Strict TypeScript config for application source
├── tsconfig.node.json # Strict TypeScript config for Vite tooling
├── vite.config.ts     # Vite + React + Tailwind CSS configuration
└── README.md
```

## Getting Started

### Prerequisites

- Node.js 20+ (tested with Node 22)
- npm 10+

### Installation

```bash
cd frontend
npm install
```

### Development

```bash
npm run dev
```

Starts the Vite development server (default: `http://localhost:5173`).

### Linting, Type Checking & Tests

```bash
npm run lint
npm run typecheck
npm test
```

- `npm run lint` runs ESLint (`eslint.config.js`) across TypeScript and React Hooks rules.
- `npm run typecheck` runs `tsc -b --noEmit` with strict TypeScript checking enabled.
- `npm test` runs Vitest (`jsdom` + Testing Library) covering `apiClient`, `env`, health API integration, application shell components, authentication/workspace switching, and administration UI/multi-tenant isolation.

## Authentication, Workspaces & Administration UI

- **Authentication & Session Handling (`src/app/AuthContext.tsx`, `src/lib/authApi.ts`)**: Access tokens are stored **only in memory**; session restoration uses `POST /api/v1/auth/refresh` (`credentials: 'include'` + `X-Requested-With: RootCauseUI`) with StrictMode-safe single-flight deduplication and abort coordination on newer logins/logouts.
- **Protected Routes & Role-Aware Navigation (`src/components/auth/ProtectedRoute.tsx`, `src/config/navigation.ts`)**: Enforces unauthenticated redirects (open-redirect safe), mandatory first-login password change (`/change-password`), active workspace membership requirements, and role-gated `/administration` access.
- **Workspace Switching (`src/components/layout/WorkspaceSwitcher.tsx`)**: Validates persisted `rootcause_active_workspace_id` against active memberships, updates `X-Workspace-ID` immediately, and aborts 401 retries (`WORKSPACE_CHANGED`) if the active workspace changes mid-refresh.
- **Administration Console (`src/pages/AdministrationPage.tsx`, `src/features/admin/`)**:
  - **Platform Super Admin**: Manage users (one-time temporary password display), workspaces (create/suspend/reactivate), and platform audit logs (`skipWorkspace: true`).
  - **Workspace Admin**: Manage active workspace settings, members/roles (with last-admin conflict handling), invitations (create/resend/revoke), and workspace-scoped audit logs.
- **Theme System (`src/styles/index.css`, `src/app/ThemeContext.tsx`)**: Defines reusable Tailwind `@theme` tokens for the Cream (`#F3EEE3`), Ink (`#111111`), and Burnt Orange (`#D9541E`) light theme while preserving the dark theme.

### Production Build & Preview

```bash
npm run build
npm run preview
```

Outputs the compiled production bundle to `frontend/dist/`.

## Configuration & API Integration

- Copy `.env.example` to `.env` for local development (ignored by Git).
- `VITE_APP_ENV` sets the frontend environment (`development`, `staging`, or `production`; defaults to `development`).
- `VITE_API_BASE_URL` must point to the backend service origin (e.g., `http://localhost:8000`, **not** `/api/v1`) so both root probes (`/health`, `/ready`) and versioned routes (`/api/v1/...`) resolve cleanly.
- `VITE_API_TIMEOUT_MS` sets the default `AbortController` request timeout (default `8000` ms).
- **Build-time embedding:** Vite embeds `VITE_*` values into the static `dist/` bundle at `npm run build` time; they are **not** runtime secrets. Never store backend secrets, JWT keys, database URLs, or private API keys in frontend environment variables.
