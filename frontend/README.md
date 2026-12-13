# Frontend (`frontend/`)

React + TypeScript + Vite single-page application for RootCause AI.

## Folder Structure

```text
frontend/
├── public/            # Static assets served directly by Vite
├── src/
│   ├── app/           # Application shell, router, and global providers
│   ├── assets/        # Bundled images, icons, and media assets
│   ├── components/    # Shared, reusable UI components
│   ├── config/        # Typed runtime configuration (reads from import.meta.env)
│   ├── features/      # Feature-scoped modules (components, hooks, API, types per domain)
│   ├── hooks/         # Shared custom React hooks
│   ├── lib/           # API client, utilities, and third-party wrappers
│   ├── pages/         # Route-level page components
│   ├── styles/        # Global stylesheets and design tokens
│   └── types/         # Shared TypeScript interfaces and types
├── .env.example       # Documented public Vite environment variables
└── README.md
```

## Configuration

- Copy `.env.example` to `.env` for local development (ignored by Git).
- Only expose non-sensitive, client-safe variables prefixed with `VITE_`. Never place secrets in frontend configuration.
