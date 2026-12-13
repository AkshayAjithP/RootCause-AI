"""Version 1 authentication endpoints (/api/v1/auth)."""

import uuid

from fastapi import APIRouter, Depends, Request, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import (
    AuthenticatedPrincipal,
    get_current_user,
    get_email_sender,
    verify_cookie_csrf,
)
from app.core.config import Settings, get_settings
from app.core.exceptions import UnauthorizedException
from app.core.rate_limit import get_client_ip, rate_limiter
from app.core.security import decode_access_token, hash_token
from app.db.session import get_db
from app.models.membership import WorkspaceMembership
from app.models.workspace import Workspace
from app.repositories.session_repo import SessionRepository
from app.schemas.auth import (
    AuthenticatedUserSummary,
    AuthTokenResponse,
    ChangePasswordRequest,
    CurrentUserResponse,
    ForgotPasswordRequest,
    LoginRequest,
    MessageResponse,
    ResetPasswordRequest,
    UserWorkspaceMembershipSummary,
)
from app.schemas.error import ErrorResponse
from app.services.auth_service import AuthService, IssuedTokens
from app.services.email_service import EmailSender

router = APIRouter(prefix="/auth", tags=["Authentication"])

AUTH_ERROR_RESPONSES = {
    401: {"model": ErrorResponse, "description": "Authentication failed."},
    403: {"model": ErrorResponse, "description": "Forbidden or CSRF check failed."},
    422: {"model": ErrorResponse, "description": "Validation error."},
    429: {"model": ErrorResponse, "description": "Rate limit exceeded."},
}


def _set_refresh_cookie(
    response: Response, *, refresh_token: str, settings: Settings
) -> None:
    response.set_cookie(
        key=settings.REFRESH_COOKIE_NAME,
        value=refresh_token,
        max_age=settings.REFRESH_TOKEN_EXPIRE_DAYS * 86400,
        path=settings.REFRESH_COOKIE_PATH,
        httponly=True,
        secure=settings.cookie_secure,
        samesite=settings.COOKIE_SAMESITE,
    )


def _clear_refresh_cookie(response: Response, *, settings: Settings) -> None:
    response.delete_cookie(
        key=settings.REFRESH_COOKIE_NAME,
        path=settings.REFRESH_COOKIE_PATH,
        httponly=True,
        secure=settings.cookie_secure,
        samesite=settings.COOKIE_SAMESITE,
    )


def _to_user_summary(issued: IssuedTokens) -> AuthenticatedUserSummary:
    user = issued.user
    return AuthenticatedUserSummary(
        id=user.id,
        username=user.username,
        email=user.email,
        full_name=user.full_name,
        is_super_admin=user.is_super_admin,
    )


def _to_token_response(issued: IssuedTokens, settings: Settings) -> AuthTokenResponse:
    return AuthTokenResponse(
        access_token=issued.access_token,
        expires_in=settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60,
        must_change_password=issued.user.must_change_password,
        user=_to_user_summary(issued),
    )


def _correlation_id(request: Request) -> str | None:
    value = getattr(request.state, "correlation_id", None)
    return value if isinstance(value, str) else None


@router.post(
    "/login",
    response_model=AuthTokenResponse,
    summary="Sign in with username or email",
    responses=AUTH_ERROR_RESPONSES,
)
def login(
    payload: LoginRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
) -> AuthTokenResponse:
    settings = get_settings()
    client_ip = get_client_ip(request)
    if settings.RATE_LIMIT_ENABLED:
        rate_limiter.check(
            scope="auth_login",
            client_key=client_ip,
            max_attempts=settings.LOGIN_RATE_LIMIT_MAX_ATTEMPTS,
            window_seconds=settings.LOGIN_RATE_LIMIT_WINDOW_SECONDS,
        )

    service = AuthService(settings=settings)
    issued = service.login(
        db,
        identifier=payload.identifier,
        password=payload.password,
        user_agent=request.headers.get("user-agent"),
        ip_address=client_ip,
        correlation_id=_correlation_id(request),
    )
    _set_refresh_cookie(response, refresh_token=issued.refresh_token, settings=settings)
    return _to_token_response(issued, settings)


@router.post(
    "/refresh",
    response_model=AuthTokenResponse,
    summary="Rotate refresh token cookie and issue a new access token",
    responses=AUTH_ERROR_RESPONSES,
    dependencies=[Depends(verify_cookie_csrf)],
)
def refresh_token(
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
) -> AuthTokenResponse:
    settings = get_settings()
    raw_refresh = request.cookies.get(settings.REFRESH_COOKIE_NAME)
    if not raw_refresh:
        raise UnauthorizedException("Refresh token cookie is missing.")

    service = AuthService(settings=settings)
    issued = service.refresh_session(
        db,
        raw_refresh_token=raw_refresh,
        user_agent=request.headers.get("user-agent"),
        ip_address=get_client_ip(request),
        correlation_id=_correlation_id(request),
    )
    _set_refresh_cookie(response, refresh_token=issued.refresh_token, settings=settings)
    return _to_token_response(issued, settings)


@router.post(
    "/logout",
    response_model=MessageResponse,
    summary="Revoke the current session and clear refresh cookie",
    responses=AUTH_ERROR_RESPONSES,
    dependencies=[Depends(verify_cookie_csrf)],
)
def logout(
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
) -> MessageResponse:
    settings = get_settings()
    session_id: uuid.UUID | None = None
    actor_user_id: uuid.UUID | None = None

    auth_header = request.headers.get("authorization", "")
    if auth_header.lower().startswith("bearer "):
        raw_jwt = auth_header[7:].strip()
        if raw_jwt:
            try:
                claims = decode_access_token(raw_jwt, settings=settings)
                session_id = claims.session_id
                actor_user_id = claims.user_id
            except UnauthorizedException:
                session_id = None

    if session_id is None:
        raw_refresh = request.cookies.get(settings.REFRESH_COOKIE_NAME)
        if raw_refresh:
            session_record = SessionRepository().get_by_token_hash(
                db, hash_token(raw_refresh)
            )
            if session_record is not None:
                session_id = session_record.id
                actor_user_id = session_record.user_id

    if session_id is not None:
        AuthService(settings=settings).revoke_session(
            db,
            session_id=session_id,
            actor_user_id=actor_user_id,
            ip_address=get_client_ip(request),
            correlation_id=_correlation_id(request),
        )

    _clear_refresh_cookie(response, settings=settings)
    return MessageResponse(message="Signed out successfully.")


@router.post(
    "/logout-all",
    response_model=MessageResponse,
    summary="Revoke all active sessions for the current user",
    responses=AUTH_ERROR_RESPONSES,
)
def logout_all(
    request: Request,
    response: Response,
    principal: AuthenticatedPrincipal = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> MessageResponse:
    settings = get_settings()
    AuthService(settings=settings).revoke_all_sessions(
        db,
        user_id=principal.user.id,
        actor_user_id=principal.user.id,
        ip_address=get_client_ip(request),
        correlation_id=_correlation_id(request),
    )
    _clear_refresh_cookie(response, settings=settings)
    return MessageResponse(message="All active sessions have been revoked.")


@router.post(
    "/change-password",
    response_model=MessageResponse,
    summary="Change password (required on first login)",
    responses=AUTH_ERROR_RESPONSES,
)
def change_password(
    payload: ChangePasswordRequest,
    request: Request,
    response: Response,
    principal: AuthenticatedPrincipal = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> MessageResponse:
    settings = get_settings()
    AuthService(settings=settings).change_password(
        db,
        user=principal.user,
        current_password=payload.current_password,
        new_password=payload.new_password,
        ip_address=get_client_ip(request),
        correlation_id=_correlation_id(request),
    )
    _clear_refresh_cookie(response, settings=settings)
    return MessageResponse(
        message="Password changed successfully. Please sign in again."
    )


@router.get(
    "/me",
    response_model=CurrentUserResponse,
    summary="Get current authenticated user and active workspace memberships",
    responses=AUTH_ERROR_RESPONSES,
)
def read_current_user(
    principal: AuthenticatedPrincipal = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> CurrentUserResponse:
    rows = db.execute(
        select(WorkspaceMembership, Workspace)
        .join(Workspace, WorkspaceMembership.workspace_id == Workspace.id)
        .where(
            WorkspaceMembership.user_id == principal.user.id,
            WorkspaceMembership.is_active.is_(True),
            Workspace.is_active.is_(True),
        )
        .order_by(Workspace.name.asc())
    ).all()

    memberships = [
        UserWorkspaceMembershipSummary(
            workspace_id=workspace.id,
            workspace_name=workspace.name,
            workspace_slug=workspace.slug,
            role=membership.role,
        )
        for membership, workspace in rows
    ]

    user = principal.user
    return CurrentUserResponse(
        user=AuthenticatedUserSummary(
            id=user.id,
            username=user.username,
            email=user.email,
            full_name=user.full_name,
            is_super_admin=user.is_super_admin,
        ),
        must_change_password=user.must_change_password,
        memberships=memberships,
    )


@router.post(
    "/forgot-password",
    response_model=MessageResponse,
    summary="Request a single-use password-reset email",
    responses=AUTH_ERROR_RESPONSES,
)
def forgot_password(
    payload: ForgotPasswordRequest,
    request: Request,
    db: Session = Depends(get_db),
    email_sender: EmailSender = Depends(get_email_sender),
) -> MessageResponse:
    settings = get_settings()
    client_ip = get_client_ip(request)
    if settings.RATE_LIMIT_ENABLED:
        rate_limiter.check(
            scope="auth_forgot_password",
            client_key=client_ip,
            max_attempts=settings.FORGOT_PASSWORD_RATE_LIMIT_MAX_ATTEMPTS,
            window_seconds=settings.FORGOT_PASSWORD_RATE_LIMIT_WINDOW_SECONDS,
        )

    reset_url_base = f"{settings.FRONTEND_BASE_URL.rstrip('/')}/reset-password"
    AuthService(settings=settings, email_sender=email_sender).request_password_reset(
        db,
        email=payload.email,
        reset_url_base=reset_url_base,
        ip_address=client_ip,
        correlation_id=_correlation_id(request),
    )
    return MessageResponse(
        message="If an active account exists for that email, password reset instructions have been sent."
    )


@router.post(
    "/reset-password",
    response_model=MessageResponse,
    summary="Reset password using a single-use reset token",
    responses=AUTH_ERROR_RESPONSES,
)
def reset_password(
    payload: ResetPasswordRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
) -> MessageResponse:
    settings = get_settings()
    AuthService(settings=settings).confirm_password_reset(
        db,
        raw_token=payload.token,
        new_password=payload.new_password,
        ip_address=get_client_ip(request),
        correlation_id=_correlation_id(request),
    )
    _clear_refresh_cookie(response, settings=settings)
    return MessageResponse(
        message="Password has been reset successfully. Please sign in."
    )
