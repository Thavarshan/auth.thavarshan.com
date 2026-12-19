"""Administrator routes for managing user accounts."""

from __future__ import annotations

from typing import cast
from uuid import UUID  # noqa: TC003

from fastapi import APIRouter, Query, Response
from pydantic import EmailStr

from auth_thavarshan_com.api.dependencies import (
    CurrentAdmin,
    UserManagementServiceDep,
)
from auth_thavarshan_com.contracts.errors import (
    AdminProtectedError,
    DuplicateUsernameError,
    InactiveAccountError,
    UserNotFoundError,
)
from auth_thavarshan_com.contracts.errors.api_error import ApiError
from auth_thavarshan_com.contracts.models import (
    AdminUpdateUserRequest,
    UpdateRolesRequest,
    UserPageResponse,
    UserResponse,
)

router = APIRouter()


@router.get("/v1/users", response_model=UserPageResponse)
async def list_users(
    _admin_id: CurrentAdmin,
    user_management: UserManagementServiceDep,
    limit: int = Query(default=20, ge=1, le=100),
    cursor: UUID | None = None,
    email: EmailStr | None = None,
) -> UserPageResponse:
    """List users in stable ID order, optionally matching an exact email."""
    page = await user_management.list_users(
        limit=limit,
        cursor=str(cursor) if cursor is not None else None,
        email=str(email) if email is not None else None,
    )
    return UserPageResponse(**page)


@router.get("/v1/users/{user_id}", response_model=UserResponse)
async def get_user(
    user_id: str,
    _admin_id: CurrentAdmin,
    user_management: UserManagementServiceDep,
) -> UserResponse:
    """Return a user's public profile, including inactive accounts."""
    try:
        user = await user_management.get_user(user_id)
    except UserNotFoundError as exc:
        raise ApiError(404, "user_not_found", "User was not found") from exc
    return UserResponse(**user)


@router.patch("/v1/users/{user_id}", response_model=UserResponse)
async def update_user(
    body: AdminUpdateUserRequest,
    user_id: str,
    _admin_id: CurrentAdmin,
    user_management: UserManagementServiceDep,
) -> UserResponse:
    """Update allowlisted profile, activation, and admin fields."""
    updates: dict[str, str | bool | None] = {}
    for field in ("first_name", "last_name", "username", "phone"):
        if field in body.model_fields_set:
            updates[field] = cast("str", getattr(body, field))
    if "date_of_birth" in body.model_fields_set:
        updates["date_of_birth"] = (
            body.date_of_birth.isoformat()
            if body.date_of_birth is not None
            else None
        )
    for field in ("is_active", "is_admin"):
        if field in body.model_fields_set:
            updates[field] = cast("bool", getattr(body, field))

    try:
        user = await user_management.update_user(user_id, updates)
    except UserNotFoundError as exc:
        raise ApiError(404, "user_not_found", "User was not found") from exc
    except AdminProtectedError as exc:
        raise ApiError(
            403,
            "admin_protected",
            "Permanent administrator accounts cannot be deactivated or demoted",
        ) from exc
    except DuplicateUsernameError as exc:
        raise ApiError(
            409, "username_in_use", "This username is already taken"
        ) from exc
    return UserResponse(**user)


@router.delete("/v1/users/{user_id}", status_code=204)
async def delete_user(
    user_id: str,
    _admin_id: CurrentAdmin,
    user_management: UserManagementServiceDep,
) -> Response:
    """Permanently delete a user account and its dependent records."""
    try:
        await user_management.delete_user(user_id)
    except UserNotFoundError as exc:
        raise ApiError(404, "user_not_found", "User was not found") from exc
    except AdminProtectedError as exc:
        raise ApiError(
            403,
            "admin_protected",
            "Permanent administrator accounts cannot be deleted",
        ) from exc
    return Response(status_code=204)


@router.put("/v1/users/{user_id}/roles", response_model=UserResponse)
async def update_user_roles(
    body: UpdateRolesRequest,
    user_id: str,
    _admin_id: CurrentAdmin,
    user_management: UserManagementServiceDep,
) -> UserResponse:
    """Replace a user's role list; administrators only."""
    try:
        user = await user_management.assign_roles(user_id, body.roles)
    except UserNotFoundError as exc:
        raise ApiError(404, "user_not_found", "User was not found") from exc
    except InactiveAccountError as exc:
        raise ApiError(403, "account_inactive", "Account is inactive") from exc
    return UserResponse(**user)
