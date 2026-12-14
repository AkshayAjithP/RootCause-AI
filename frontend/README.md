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
- `npm test` runs Vitest (`vitest.config.ts` with `jsdom` + Testing Library) covering `apiClient`, `env`, health API integration, and application shell components.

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
