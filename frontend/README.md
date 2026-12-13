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

### Type Checking

```bash
npm run typecheck
```

Runs `tsc -b --noEmit` with strict TypeScript checking enabled.

### Production Build & Preview

```bash
npm run build
npm run preview
```

Outputs the compiled production bundle to `frontend/dist/`.

## Configuration

- Copy `.env.example` to `.env` for local development (ignored by Git).
- Only expose non-sensitive, client-safe variables prefixed with `VITE_`. Never place secrets in frontend configuration.
