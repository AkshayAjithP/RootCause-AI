"""System and health-check response schemas."""

from typing import Literal

from pydantic import BaseModel, Field


class RootStatusResponse(BaseModel):
    """Response payload for the service root endpoint."""

    name: str = Field(..., examples=["RootCause AI"])
    status: str = Field(..., examples=["ok"])


class ComponentStatus(BaseModel):
    """Readiness status for an individual subsystem check."""

    status: Literal["ready", "degraded", "unavailable"] = Field(
        ..., examples=["ready"]
    )


class HealthResponse(BaseModel):
    """Response payload for liveness health checks (GET /health)."""

    name: str = Field(..., examples=["RootCause AI"])
    version: str = Field(..., examples=["0.1.0"])
    environment: str = Field(..., examples=["development"])
    status: Literal["healthy"] = Field(..., examples=["healthy"])


class ReadinessResponse(BaseModel):
    """Response payload for readiness checks (GET /ready)."""

    name: str = Field(..., examples=["RootCause AI"])
    version: str = Field(..., examples=["0.1.0"])
    environment: str = Field(..., examples=["development"])
    status: Literal["ready", "not_ready"] = Field(..., examples=["ready"])
    checks: dict[str, ComponentStatus] = Field(
        default_factory=dict,
        examples=[{"application": {"status": "ready"}}],
    )
