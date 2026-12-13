# Infrastructure (`infra/`)

Deployment and containerization configurations for RootCause AI targeting **Google Cloud Run**.

## Structure

- `docker/` — Dockerfiles for building production backend and frontend container images.
- `cloudrun/` — Google Cloud Run service definitions, deployment scripts, and environment mappings.

## Security Note

Never store secrets, `.env` files, or service account JSON keys inside `infra/`. Reference Google Secret Manager secrets by name in Cloud Run configurations.
