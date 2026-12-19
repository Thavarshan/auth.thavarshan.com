"""Authentication dependencies shared by protected route handlers."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Annotated, Any, cast

from fastapi import Depends, Request

from auth_thavarshan_com.api.providers import (
    AccessTokenServiceDep,
    AuthenticationServiceDep,
    EmailChangeServiceDep,
    InvitationServiceDep,
    PasswordChangeServiceDep,
    ProfileServiceDep,
    RateLimitServiceDep,
    RegistrationServiceDep,
    SessionServiceDep,
    UserManagementServiceDep,
    UserRepositoryDep,
    VerificationServiceDep,
)
from auth_thavarshan_com.api.resources import get_db, get_env
from auth_thavarshan_com.contracts.errors.api_error import ApiError
from auth_thavarshan_com.contracts.errors.token_error import TokenError


async def current_user_id(
    request: Request,
    token_service: AccessTokenServiceDep,
    users: UserRepositoryDep,
) -> str:
    """Verify the bearer token and load its current active user."""
    header = request.headers.get("authorization", "")
    scheme, _, token = header.partition(" ")
    token = token.strip()
    if scheme.lower() != "bearer" or not token:
        raise ApiError(401, "missing_token", "Authentication required")
    try:
        payload = token_service.verify(token)
    except TokenError as exc:
        raise ApiError(
            401, "invalid_token", "Invalid or expired access token"
        ) from exc

    user = await users.get_public(str(payload["sub"]))
    if user is None:
        raise ApiError(401, "invalid_token", "Invalid or expired access token")
    if not int(user["is_active"]):
        raise ApiError(403, "account_inactive", "Account is inactive")
    if int(payload.get("ver", 0)) != int(user["token_version"]):
        raise ApiError(401, "invalid_token", "Invalid or expired access token")

    request.state.current_user = dict(user)
    return str(user["id"])


async def current_admin_id(
    request: Request,
    _user_id: Annotated[str, Depends(current_user_id)],
) -> str:
    """Require the current authenticated user to be an administrator."""
    current = cast(
        "Mapping[str, Any] | None",
        getattr(request.state, "current_user", None),
    )
    if not isinstance(current, Mapping) or not int(current.get("is_admin", 0)):
        raise ApiError(403, "admin_required", "Administrator access required")
    return str(current["id"])


CurrentUser = Annotated[str, Depends(current_user_id)]
CurrentAdmin = Annotated[str, Depends(current_admin_id)]

__all__ = [
    "AccessTokenServiceDep",
    "AuthenticationServiceDep",
    "CurrentAdmin",
    "CurrentUser",
    "EmailChangeServiceDep",
    "InvitationServiceDep",
    "PasswordChangeServiceDep",
    "ProfileServiceDep",
    "RateLimitServiceDep",
    "RegistrationServiceDep",
    "SessionServiceDep",
    "UserManagementServiceDep",
    "UserRepositoryDep",
    "VerificationServiceDep",
    "current_admin_id",
    "current_user_id",
    "get_db",
    "get_env",
]
