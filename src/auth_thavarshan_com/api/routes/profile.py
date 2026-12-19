"""Authenticated routes for reading and managing the current user's profile.

The bearer-token dependency supplies the user identifier; services enforce
account state and admin protections before mutations are persisted.
"""

from __future__ import annotations

from typing import Any, cast

from fastapi import APIRouter, Request, Response

from auth_thavarshan_com.api.dependencies import (
    CurrentAdmin,
    CurrentUser,
    EmailChangeServiceDep,
    PasswordChangeServiceDep,
    ProfileServiceDep,
    RateLimitServiceDep,
)
from auth_thavarshan_com.contracts.errors import (
    AdminProtectedError,
    DuplicateEmailError,
    DuplicateUsernameError,
    EmailDeliveryError,
    EmailUnchangedError,
    InactiveAccountError,
    InvalidCredentialsError,
    InvalidEmailChangeTokenError,
    UserNotFoundError,
)
from auth_thavarshan_com.contracts.errors.api_error import ApiError
from auth_thavarshan_com.contracts.models import (
    ChangeEmailRequest,
    ChangePasswordRequest,
    ConfirmEmailChangeRequest,
    EmailChangeResponse,
    MessageResponse,
    UpdateProfileRequest,
    UpdateRolesRequest,
    UserResponse,
)

router = APIRouter()


def _client_ip(request: Request) -> str:
    """Use Cloudflare's client address, with the local ASGI host as fallback."""
    forwarded = request.headers.get("cf-connecting-ip", "").strip()
    if forwarded:
        return forwarded
    if request.client is not None:
        return request.client.host
    return "unknown"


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


@router.put("/v1/users/{user_id}/roles", response_model=UserResponse)
async def update_user_roles(
    body: UpdateRolesRequest,
    user_id: str,
    _admin_id: CurrentAdmin,
    profile_service: ProfileServiceDep,
) -> UserResponse:
    """Replace a user's role list; administrators only."""
    try:
        user = await profile_service.assign_roles(user_id, body.roles)
    except UserNotFoundError as exc:
        raise ApiError(404, "user_not_found", "User was not found") from exc
    except InactiveAccountError as exc:
        raise ApiError(403, "account_inactive", "Account is inactive") from exc
    return UserResponse(**user)


@router.post(
    "/v1/me/email",
    response_model=EmailChangeResponse,
    status_code=202,
)
async def request_email_change(
    body: ChangeEmailRequest,
    user_id: CurrentUser,
    request: Request,
    email_changes: EmailChangeServiceDep,
    rate_limiter: RateLimitServiceDep,
) -> EmailChangeResponse:
    """Request a password-confirmed change without changing the active email."""
    cached = cast(
        "dict[str, Any] | None", getattr(request.state, "current_user", None)
    )
    current_email = (
        str(cached.get("email", "")) if isinstance(cached, dict) else ""
    )
    if current_email:
        retry_after = await rate_limiter.check_login(
            _client_ip(request), current_email
        )
        if retry_after is not None:
            raise ApiError(
                429,
                "rate_limited",
                "Too many attempts; please try again later",
                headers={"Retry-After": str(retry_after)},
            )
    try:
        sent = await email_changes.request_change(
            user_id,
            new_email=str(body.new_email),
            password=body.password,
        )
    except UserNotFoundError as exc:
        raise ApiError(
            401, "invalid_token", "Invalid or expired access token"
        ) from exc
    except InactiveAccountError as exc:
        raise ApiError(403, "account_inactive", "Account is inactive") from exc
    except InvalidCredentialsError as exc:
        if current_email:
            await rate_limiter.record_login_failure(current_email)
        raise ApiError(
            401, "invalid_credentials", "Current password is incorrect"
        ) from exc
    except EmailUnchangedError as exc:
        raise ApiError(
            409, "email_unchanged", "This is already your current email"
        ) from exc
    except DuplicateEmailError as exc:
        raise ApiError(
            409, "email_in_use", "An account with this email already exists"
        ) from exc
    except EmailDeliveryError as exc:
        raise ApiError(
            503,
            "email_delivery_failed",
            "Verification email could not be sent; please try again",
        ) from exc
    if current_email:
        await rate_limiter.record_login_success(current_email)
    return EmailChangeResponse(
        message=(
            "Confirm the change using the verification link sent to the "
            "new address"
            if sent
            else "Email change requested"
        ),
        email_verification_sent=sent,
    )


@router.post(
    "/v1/me/email/confirm",
    response_model=MessageResponse,
)
async def confirm_email_change(
    body: ConfirmEmailChangeRequest,
    request: Request,
    email_changes: EmailChangeServiceDep,
    rate_limiter: RateLimitServiceDep,
) -> MessageResponse:
    """Confirm a pending email change using its emailed one-time token."""
    retry_after = await rate_limiter.check_verify_email(_client_ip(request))
    if retry_after is not None:
        raise ApiError(
            429,
            "rate_limited",
            "Too many attempts; please try again later",
            headers={"Retry-After": str(retry_after)},
        )
    try:
        await email_changes.confirm_change(body.token)
    except InvalidEmailChangeTokenError as exc:
        raise ApiError(
            400,
            "invalid_email_change_token",
            "Email-change token is invalid or expired",
        ) from exc
    except DuplicateEmailError as exc:
        raise ApiError(
            409, "email_in_use", "An account with this email already exists"
        ) from exc
    return MessageResponse(message="Email address updated")


@router.post("/v1/me/password", status_code=204)
async def change_password(
    body: ChangePasswordRequest,
    user_id: CurrentUser,
    request: Request,
    password_changes: PasswordChangeServiceDep,
    rate_limiter: RateLimitServiceDep,
) -> Response:
    """Change the current password and revoke every outstanding token."""
    cached = cast(
        "dict[str, Any] | None", getattr(request.state, "current_user", None)
    )
    current_email = (
        str(cached.get("email", "")) if isinstance(cached, dict) else ""
    )
    if current_email:
        retry_after = await rate_limiter.check_login(
            _client_ip(request), current_email
        )
        if retry_after is not None:
            raise ApiError(
                429,
                "rate_limited",
                "Too many attempts; please try again later",
                headers={"Retry-After": str(retry_after)},
            )
    try:
        await password_changes.change_password(
            user_id,
            current_password=body.current_password,
            new_password=body.new_password,
        )
    except UserNotFoundError as exc:
        raise ApiError(
            401, "invalid_token", "Invalid or expired access token"
        ) from exc
    except InactiveAccountError as exc:
        raise ApiError(403, "account_inactive", "Account is inactive") from exc
    except InvalidCredentialsError as exc:
        if current_email:
            await rate_limiter.record_login_failure(current_email)
        raise ApiError(
            401, "invalid_credentials", "Invalid email or password"
        ) from exc
    if current_email:
        await rate_limiter.record_login_success(current_email)
    return Response(status_code=204)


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
