"""Routes for account registration, verification, login, and sessions.

Handlers validate transport models, delegate business rules to services, and
translate domain exceptions into the stable public API error contract.
"""

from __future__ import annotations

from fastapi import APIRouter, Response

from auth_thavarshan_com.api.dependencies import (
    AccessTokenServiceDep,
    AuthenticationServiceDep,
    CurrentUser,
    RegistrationServiceDep,
    SessionServiceDep,
    VerificationServiceDep,
)
from auth_thavarshan_com.contracts.errors import (
    DuplicateEmailError,
    DuplicateUsernameError,
    EmailDeliveryError,
    EmailNotVerifiedError,
    InactiveAccountError,
    InvalidCredentialsError,
    InvalidRefreshTokenError,
    InvalidVerificationTokenError,
    RefreshTokenReuseError,
)
from auth_thavarshan_com.contracts.errors.api_error import ApiError
from auth_thavarshan_com.contracts.models import (
    LoginRequest,
    LogoutRequest,
    MessageResponse,
    RefreshRequest,
    RegisterRequest,
    RegisterResponse,
    TokenResponse,
    UserResponse,
    VerifyEmailRequest,
)
from auth_thavarshan_com.core.validation import normalize_email

router = APIRouter()


@router.post(
    "/v1/register",
    response_model=RegisterResponse,
    status_code=201,
)
async def register(
    body: RegisterRequest,
    registration_service: RegistrationServiceDep,
) -> RegisterResponse:
    """Register an unverified account and send a verification email."""
    try:
        user, sent = await registration_service.register(
            first_name=body.first_name,
            last_name=body.last_name,
            email=normalize_email(str(body.email)),
            phone=body.phone,
            password=body.password,
            date_of_birth=(
                body.date_of_birth.isoformat()
                if body.date_of_birth is not None
                else None
            ),
        )
    except DuplicateEmailError as exc:
        raise ApiError(
            409,
            "email_in_use",
            "An account with this email already exists",
        ) from exc
    except DuplicateUsernameError as exc:
        raise ApiError(
            409,
            "username_in_use",
            "This username is already taken",
        ) from exc
    except EmailDeliveryError as exc:
        raise ApiError(
            503,
            "email_delivery_failed",
            "Verification email could not be sent; please try again",
        ) from exc
    return RegisterResponse(
        user=UserResponse(**user), email_verification_sent=sent
    )


@router.post("/v1/verify-email", response_model=MessageResponse)
async def verify_email_endpoint(
    body: VerifyEmailRequest,
    verification_service: VerificationServiceDep,
) -> MessageResponse:
    """Consume a one-time email verification token."""
    try:
        await verification_service.verify_email(body.token)
    except InvalidVerificationTokenError as exc:
        raise ApiError(
            400,
            "invalid_verification_token",
            "Verification token is invalid or expired",
        ) from exc
    return MessageResponse(message="Email verified")


@router.post("/v1/login", response_model=TokenResponse)
async def login(
    body: LoginRequest,
    authentication_service: AuthenticationServiceDep,
    token_service: AccessTokenServiceDep,
) -> TokenResponse:
    """Authenticate an eligible user and issue a new token pair."""
    try:
        user, refresh_token = await authentication_service.authenticate(
            email=str(body.email),
            password=body.password,
        )
    except InvalidCredentialsError as exc:
        raise ApiError(
            401, "invalid_credentials", "Invalid email or password"
        ) from exc
    except InactiveAccountError as exc:
        raise ApiError(403, "account_inactive", "Account is inactive") from exc
    except EmailNotVerifiedError as exc:
        raise ApiError(
            403, "email_not_verified", "Email address is not verified"
        ) from exc
    access_token, expires_in = token_service.sign(str(user["id"]))
    return TokenResponse(
        access_token=access_token,
        refresh_token=refresh_token,
        expires_in=expires_in,
    )


@router.post("/v1/refresh", response_model=TokenResponse)
async def refresh(
    body: RefreshRequest,
    session_service: SessionServiceDep,
    token_service: AccessTokenServiceDep,
) -> TokenResponse:
    """Rotate the supplied refresh token and return a new token pair."""
    try:
        user_id, refresh_token = await session_service.rotate_refresh_token(
            body.refresh_token
        )
    except (InvalidRefreshTokenError, RefreshTokenReuseError) as exc:
        raise ApiError(
            401, "invalid_refresh_token", "Invalid refresh token"
        ) from exc
    access_token, expires_in = token_service.sign(user_id)
    return TokenResponse(
        access_token=access_token,
        refresh_token=refresh_token,
        expires_in=expires_in,
    )


@router.post("/v1/logout", status_code=204)
async def logout(
    body: LogoutRequest, session_service: SessionServiceDep
) -> Response:
    """Revoke the session associated with a refresh token."""
    await session_service.revoke_session(body.refresh_token)
    return Response(status_code=204)


@router.post("/v1/logout-all", status_code=204)
async def logout_all(
    user_id: CurrentUser, session_service: SessionServiceDep
) -> Response:
    """Revoke every active session for the authenticated user."""
    await session_service.revoke_all_sessions(user_id)
    return Response(status_code=204)
