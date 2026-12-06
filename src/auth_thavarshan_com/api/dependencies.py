"""FastAPI dependencies and request-scoped adapters."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Annotated, Any, cast

from fastapi import Depends, Request

from auth_thavarshan_com.contracts.errors.api_error import ApiError
from auth_thavarshan_com.contracts.errors.token_error import TokenError
from auth_thavarshan_com.contracts.protocols.email_sender import EmailSender
from auth_thavarshan_com.contracts.protocols.session_repository import (
    SessionRepository,
)
from auth_thavarshan_com.contracts.protocols.user_repository import (
    UserRepository,
)
from auth_thavarshan_com.contracts.protocols.verification_repository import (
    VerificationRepository,
)
from auth_thavarshan_com.repositories.d1_session_repository import (
    D1SessionRepository,
)
from auth_thavarshan_com.repositories.d1_user_repository import D1UserRepository
from auth_thavarshan_com.repositories.d1_verification_repository import (
    D1VerificationRepository,
)
from auth_thavarshan_com.security.tokens.access import verify_access_token
from auth_thavarshan_com.services.resend_email_sender import ResendEmailSender


def get_env(request: Request) -> Any:
    """Return the Cloudflare Worker environment for this request."""
    env = request.scope.get("env")
    if env is None:
        raise RuntimeError("Worker environment is unavailable")
    return env


def get_db(request: Request) -> Any:
    """Return the D1 binding for this request."""
    env = get_env(request)
    db: Any = getattr(env, "DB", None)
    if db is None and isinstance(env, Mapping):
        mapping = cast("Mapping[str, Any]", env)
        db = mapping.get("DB")
    if db is None:
        raise RuntimeError("D1 binding DB is unavailable")
    return db


def get_user_repository(request: Request) -> UserRepository:
    """Build the user repository for this request."""
    return D1UserRepository(get_db(request))


def get_session_repository(request: Request) -> SessionRepository:
    """Build the session repository for this request."""
    return D1SessionRepository(get_db(request))


def get_verification_repository(request: Request) -> VerificationRepository:
    """Build the verification repository for this request."""
    return D1VerificationRepository(get_db(request))


def get_email_sender(request: Request) -> EmailSender:
    """Build the email sender for this request."""
    return ResendEmailSender(get_env(request))


async def current_user_id(request: Request) -> str:
    """Authenticate a bearer access token without querying the database."""
    header = request.headers.get("authorization", "")
    scheme, _, token = header.partition(" ")
    token = token.strip()
    if scheme.lower() != "bearer" or not token:
        raise ApiError(401, "missing_token", "Authentication required")
    try:
        payload = verify_access_token(get_env(request), token)
    except TokenError as exc:
        raise ApiError(
            401, "invalid_token", "Invalid or expired access token"
        ) from exc
    return str(payload["sub"])


CurrentUser = Annotated[str, Depends(current_user_id)]
EnvDep = Annotated[Any, Depends(get_env)]
UserRepositoryDep = Annotated[UserRepository, Depends(get_user_repository)]
SessionRepositoryDep = Annotated[
    SessionRepository, Depends(get_session_repository)
]
VerificationRepositoryDep = Annotated[
    VerificationRepository, Depends(get_verification_repository)
]
EmailSenderDep = Annotated[EmailSender, Depends(get_email_sender)]
