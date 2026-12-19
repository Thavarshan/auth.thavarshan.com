"""FastAPI dependencies for Worker resources and application services.

These adapters read bindings from the active ASGI request and translate access
token claims into the authenticated user identifier used by protected routes.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Annotated, Any, cast

from fastapi import Depends, Request

from auth_thavarshan_com.api.container import ServiceContainer
from auth_thavarshan_com.contracts.errors.api_error import ApiError
from auth_thavarshan_com.contracts.errors.token_error import TokenError
from auth_thavarshan_com.contracts.protocols.user_repository import (
    UserRepository,
)
from auth_thavarshan_com.services.access_tokens import AccessTokenService
from auth_thavarshan_com.services.authentication import AuthenticationService
from auth_thavarshan_com.services.email_changes import EmailChangeService
from auth_thavarshan_com.services.invitations import InvitationService
from auth_thavarshan_com.services.password_changes import PasswordChangeService
from auth_thavarshan_com.services.profile import ProfileService
from auth_thavarshan_com.services.rate_limiting import RateLimitService
from auth_thavarshan_com.services.registration import RegistrationService
from auth_thavarshan_com.services.sessions import SessionService
from auth_thavarshan_com.services.verification import VerificationService


def get_env(request: Request) -> Any:
    """Return the Cloudflare Worker environment for this request."""
    env = request.scope.get("env")
    if env is None:
        raise RuntimeError("Worker environment is unavailable")
    return env


def get_db(request: Request) -> Any:
    """Return the D1 binding from an object or mapping-style environment."""
    env = get_env(request)
    db: Any = getattr(env, "DB", None)
    if db is None and isinstance(env, Mapping):
        mapping = cast("Mapping[str, Any]", env)
        db = mapping.get("DB")
    if db is None:
        raise RuntimeError("D1 binding DB is unavailable")
    return db


def get_container(request: Request) -> ServiceContainer:
    """Return the service container for this request."""
    container = request.scope.get("container")
    if not isinstance(container, ServiceContainer):
        raise RuntimeError("Service container is unavailable")
    return container


def get_access_token_service(request: Request) -> AccessTokenService:
    """Resolve the access-token service for this request."""
    return cast(
        "AccessTokenService",
        get_container(request).resolve(AccessTokenService, request),
    )


def get_session_service(request: Request) -> SessionService:
    """Resolve the session service for this request."""
    return cast(
        "SessionService",
        get_container(request).resolve(SessionService, request),
    )


def get_authentication_service(request: Request) -> AuthenticationService:
    """Resolve the authentication service for this request."""
    return cast(
        "AuthenticationService",
        get_container(request).resolve(AuthenticationService, request),
    )


def get_registration_service(request: Request) -> RegistrationService:
    """Resolve the registration service for this request."""
    return cast(
        "RegistrationService",
        get_container(request).resolve(RegistrationService, request),
    )


def get_verification_service(request: Request) -> VerificationService:
    """Resolve the verification service for this request."""
    return cast(
        "VerificationService",
        get_container(request).resolve(VerificationService, request),
    )


def get_profile_service(request: Request) -> ProfileService:
    """Resolve the profile service for this request."""
    return cast(
        "ProfileService",
        get_container(request).resolve(ProfileService, request),
    )


def get_email_change_service(request: Request) -> EmailChangeService:
    """Resolve the email-change service."""
    return cast(
        "EmailChangeService",
        get_container(request).resolve(EmailChangeService, request),
    )


def get_password_change_service(request: Request) -> PasswordChangeService:
    """Resolve the password-change service."""
    return cast(
        "PasswordChangeService",
        get_container(request).resolve(PasswordChangeService, request),
    )


def get_invitation_service(request: Request) -> InvitationService:
    """Resolve the invitation service."""
    return cast(
        "InvitationService",
        get_container(request).resolve(InvitationService, request),
    )


def get_user_repository(request: Request) -> UserRepository:
    """Resolve the user repository for this request."""
    return cast(
        "UserRepository",
        get_container(request).resolve(UserRepository, request),
    )


async def current_user_id(request: Request) -> str:
    """Validate the bearer token and return its subject claim.

    After the local signature check, the user's current state is read
    from D1: a missing account is an invalid token, a deactivated
    account is forbidden (matching profile-route semantics), and a
    token-version mismatch (logout-all, deactivation) is an invalid
    token. Revocation therefore takes effect on the next request
    instead of at token expiry.
    """
    header = request.headers.get("authorization", "")
    scheme, _, token = header.partition(" ")
    token = token.strip()
    if scheme.lower() != "bearer" or not token:
        raise ApiError(401, "missing_token", "Authentication required")
    try:
        payload = get_access_token_service(request).verify(token)
    except TokenError as exc:
        raise ApiError(
            401, "invalid_token", "Invalid or expired access token"
        ) from exc
    user_id = str(payload["sub"])
    user = await get_user_repository(request).get_public(user_id)
    if user is None:
        raise ApiError(401, "invalid_token", "Invalid or expired access token")
    if not int(user["is_active"]):
        raise ApiError(403, "account_inactive", "Account is inactive")
    if int(payload.get("ver", 0)) != int(user["token_version"]):
        raise ApiError(401, "invalid_token", "Invalid or expired access token")
    request.state.current_user = dict(user)
    return user_id


async def current_admin_id(request: Request) -> str:
    """Require a valid bearer token belonging to an administrator."""
    user_id = await current_user_id(request)
    current = cast(
        "Mapping[str, Any] | None",
        getattr(request.state, "current_user", None),
    )
    if not isinstance(current, dict) or not int(current.get("is_admin", 0)):
        raise ApiError(403, "admin_required", "Administrator access required")
    return user_id


def get_rate_limit_service(request: Request) -> RateLimitService:
    """Resolve the rate-limit service for this request."""
    return cast(
        "RateLimitService",
        get_container(request).resolve(RateLimitService, request),
    )


CurrentUser = Annotated[str, Depends(current_user_id)]
CurrentAdmin = Annotated[str, Depends(current_admin_id)]
AccessTokenServiceDep = Annotated[
    AccessTokenService, Depends(get_access_token_service)
]
SessionServiceDep = Annotated[SessionService, Depends(get_session_service)]
AuthenticationServiceDep = Annotated[
    AuthenticationService, Depends(get_authentication_service)
]
RegistrationServiceDep = Annotated[
    RegistrationService, Depends(get_registration_service)
]
VerificationServiceDep = Annotated[
    VerificationService, Depends(get_verification_service)
]
ProfileServiceDep = Annotated[ProfileService, Depends(get_profile_service)]
EmailChangeServiceDep = Annotated[
    EmailChangeService, Depends(get_email_change_service)
]
PasswordChangeServiceDep = Annotated[
    PasswordChangeService, Depends(get_password_change_service)
]
InvitationServiceDep = Annotated[
    InvitationService, Depends(get_invitation_service)
]
RateLimitServiceDep = Annotated[
    RateLimitService, Depends(get_rate_limit_service)
]
UserRepositoryDep = Annotated[UserRepository, Depends(get_user_repository)]
