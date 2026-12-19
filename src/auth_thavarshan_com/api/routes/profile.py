"""Authenticated routes for reading and managing the current user's profile.

The bearer-token dependency supplies the user identifier; services enforce
account state and admin protections before mutations are persisted.
"""

from __future__ import annotations

from typing import Any, cast

from fastapi import APIRouter, Request, Response

from auth_thavarshan_com.api.dependencies import CurrentUser, ProfileServiceDep
from auth_thavarshan_com.contracts.errors import (
    AdminProtectedError,
    DuplicateUsernameError,
    InactiveAccountError,
    UserNotFoundError,
)
from auth_thavarshan_com.contracts.errors.api_error import ApiError
from auth_thavarshan_com.contracts.models import (
    UpdateProfileRequest,
    UserResponse,
)

router = APIRouter()


@router.get("/v1/me", response_model=UserResponse)
async def me(
    user_id: CurrentUser,
    request: Request,
    profile_service: ProfileServiceDep,
) -> UserResponse:
    """Return the authenticated user's public, non-secret profile fields."""
    cached = getattr(request.state, "current_user", None)
    if isinstance(cached, dict):
        return UserResponse(**cast("dict[str, Any]", cached))
    try:
        user = await profile_service.get_current_user(user_id)
    except UserNotFoundError as exc:
        raise ApiError(
            401, "invalid_token", "Invalid or expired access token"
        ) from exc
    except InactiveAccountError as exc:
        raise ApiError(403, "account_inactive", "Account is inactive") from exc
    return UserResponse(**user)


@router.patch("/v1/me", response_model=UserResponse)
async def update_me(
    body: UpdateProfileRequest,
    user_id: CurrentUser,
    profile_service: ProfileServiceDep,
) -> UserResponse:
    """Update only profile fields explicitly present in the request body."""
    updates: dict[str, str | None] = {}
    if "first_name" in body.model_fields_set:
        updates["first_name"] = body.first_name
    if "last_name" in body.model_fields_set:
        updates["last_name"] = body.last_name
    if "username" in body.model_fields_set:
        updates["username"] = body.username
    if "phone" in body.model_fields_set:
        updates["phone"] = body.phone
    if "date_of_birth" in body.model_fields_set:
        updates["date_of_birth"] = (
            body.date_of_birth.isoformat()
            if body.date_of_birth is not None
            else None
        )
    try:
        user = await profile_service.update_current_user(user_id, updates)
    except UserNotFoundError as exc:
        raise ApiError(
            401, "invalid_token", "Invalid or expired access token"
        ) from exc
    except InactiveAccountError as exc:
        raise ApiError(403, "account_inactive", "Account is inactive") from exc
    except DuplicateUsernameError as exc:
        raise ApiError(
            409, "username_in_use", "This username is already taken"
        ) from exc
    return UserResponse(**user)


@router.delete("/v1/me", status_code=204)
async def delete_me(
    user_id: CurrentUser, profile_service: ProfileServiceDep
) -> Response:
    """Permanently delete the authenticated user's account."""
    try:
        await profile_service.delete_current_user(user_id)
    except UserNotFoundError as exc:
        raise ApiError(
            401, "invalid_token", "Invalid or expired access token"
        ) from exc
    except InactiveAccountError as exc:
        raise ApiError(403, "account_inactive", "Account is inactive") from exc
    except AdminProtectedError as exc:
        raise ApiError(
            403, "admin_protected", "Admin accounts cannot be deleted"
        ) from exc
    return Response(status_code=204)
