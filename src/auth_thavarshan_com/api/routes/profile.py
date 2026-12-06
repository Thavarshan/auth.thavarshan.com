"""Self-service profile routes."""

from __future__ import annotations

from fastapi import APIRouter, Response

from auth_thavarshan_com.api.dependencies import CurrentUser, UserRepositoryDep
from auth_thavarshan_com.contracts.errors import (
    AdminProtectedError,
    InactiveAccountError,
    UserNotFoundError,
)
from auth_thavarshan_com.contracts.errors.api_error import ApiError
from auth_thavarshan_com.contracts.models import (
    UpdateProfileRequest,
    UserResponse,
)
from auth_thavarshan_com.services import profile

router = APIRouter()


@router.get("/v1/auth/me", response_model=UserResponse)
async def me(user_id: CurrentUser, users: UserRepositoryDep) -> UserResponse:
    """Return the authenticated user's public profile."""
    try:
        user = await profile.get_current_user(users, user_id)
    except UserNotFoundError as exc:
        raise ApiError(
            401, "invalid_token", "Invalid or expired access token"
        ) from exc
    except InactiveAccountError as exc:
        raise ApiError(403, "account_inactive", "Account is inactive") from exc
    return UserResponse(**user)


@router.patch("/v1/auth/me", response_model=UserResponse)
async def update_me(
    body: UpdateProfileRequest,
    user_id: CurrentUser,
    users: UserRepositoryDep,
) -> UserResponse:
    """Update the authenticated user's mutable profile fields."""
    updates: dict[str, str | None] = {}
    if "first_name" in body.model_fields_set:
        updates["first_name"] = body.first_name
    if "last_name" in body.model_fields_set:
        updates["last_name"] = body.last_name
    if "phone" in body.model_fields_set:
        updates["phone"] = body.phone
    if "date_of_birth" in body.model_fields_set:
        updates["date_of_birth"] = (
            body.date_of_birth.isoformat()
            if body.date_of_birth is not None
            else None
        )
    try:
        user = await profile.update_current_user(users, user_id, updates)
    except UserNotFoundError as exc:
        raise ApiError(
            401, "invalid_token", "Invalid or expired access token"
        ) from exc
    except InactiveAccountError as exc:
        raise ApiError(403, "account_inactive", "Account is inactive") from exc
    return UserResponse(**user)


@router.delete("/v1/auth/me", status_code=204)
async def delete_me(user_id: CurrentUser, users: UserRepositoryDep) -> Response:
    """Permanently delete the authenticated user's account."""
    try:
        await profile.delete_current_user(users, user_id)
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
