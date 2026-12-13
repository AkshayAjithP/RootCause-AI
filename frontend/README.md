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

### Type Checking & Tests

```bash
npm run typecheck
npm test
```

- `npm run typecheck` runs `tsc -b --noEmit` with strict TypeScript checking enabled.
- `npm test` runs Vitest unit/integration tests (including `apiClient` error, timeout, and correlation ID tests).

### Production Build & Preview

```bash
npm run build
npm run preview
```

Outputs the compiled production bundle to `frontend/dist/`.

## Configuration & API Integration

- Copy `.env.example` to `.env` for local development (ignored by Git).
- `VITE_API_BASE_URL` must point to the backend service origin (e.g., `http://localhost:8000`, **not** `/api/v1`) so both root probes (`/health`, `/ready`) and versioned routes (`/api/v1/...`) resolve cleanly.
- `VITE_API_TIMEOUT_MS` sets the default `AbortController` request timeout (default `8000` ms).
- Only expose non-sensitive, client-safe variables prefixed with `VITE_`. Never place secrets in frontend configuration.

## Authentication & Workspace Switching

- **In-memory access tokens**: Access tokens are stored strictly in React memory (`AuthContext`), while refresh tokens remain in backend-managed `HttpOnly` cookies (`credentials: 'include'`).
- **Single-flight refresh**: Concurrent `401` responses and React `StrictMode` startup restoration share one in-flight `POST /api/v1/auth/refresh` request with `X-Requested-With: RootCauseUI`.
- **Route protection**: Unauthenticated users are redirected to `/login` (with validated internal `from` paths), and users with `must_change_password=true` are routed to `/change-password`.
- **Workspace context**: Active workspace selection is validated against `/api/v1/auth/me` memberships and injected as `X-Workspace-ID` on workspace-scoped API calls. Super Admin accounts without explicit workspace membership do not receive implicit workspace access.
- **Administration UI (`/administration`)**: Role-scoped tabs for **Workspace Admin** (`Members`, `Invitations`, `Workspace Settings`, `Workspace Audit Logs`) and **Super Admin** (`Platform Users`, `Platform Workspaces`, `Platform Audit Logs`). Generated temporary passwords are kept strictly in transient React state and cleared on dismissal or unmount.
