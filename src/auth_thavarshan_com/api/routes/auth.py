"""Authentication routes."""

from __future__ import annotations

from fastapi import APIRouter, Response

from auth_thavarshan_com.api.dependencies import (
    CurrentUser,
    EmailSenderDep,
    EnvDep,
    SessionRepositoryDep,
    UserRepositoryDep,
    VerificationRepositoryDep,
)
from auth_thavarshan_com.contracts.errors import (
    DuplicateEmailError,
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
from auth_thavarshan_com.security.tokens.access import sign_access_token
from auth_thavarshan_com.services import (
    authentication,
    registration,
    sessions,
    verification,
)

router = APIRouter()


@router.post(
    "/v1/auth/register",
    response_model=RegisterResponse,
    status_code=201,
)
async def register(
    body: RegisterRequest,
    users: UserRepositoryDep,
    verifications: VerificationRepositoryDep,
    email_sender: EmailSenderDep,
) -> RegisterResponse:
    """Register an unverified account and send a verification email."""
    try:
        user, sent = await registration.register_user(
            users,
            verifications,
            email_sender,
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
    except EmailDeliveryError as exc:
        raise ApiError(
            503,
            "email_delivery_failed",
            "Verification email could not be sent; please try again",
        ) from exc
    return RegisterResponse(
        user=UserResponse(**user), email_verification_sent=sent
    )


@router.post("/v1/auth/verify-email", response_model=MessageResponse)
async def verify_email_endpoint(
    body: VerifyEmailRequest,
    verifications: VerificationRepositoryDep,
) -> MessageResponse:
    """Consume an email verification token."""
    try:
        await verification.verify_email(verifications, body.token)
    except InvalidVerificationTokenError as exc:
        raise ApiError(
            400,
            "invalid_verification_token",
            "Verification token is invalid or expired",
        ) from exc
    return MessageResponse(message="Email verified")


@router.post("/v1/auth/login", response_model=TokenResponse)
async def login(
    body: LoginRequest,
    users: UserRepositoryDep,
    session_store: SessionRepositoryDep,
    env: EnvDep,
) -> TokenResponse:
    """Authenticate a user and issue a token pair."""
    try:
        user, refresh_token = await authentication.authenticate(
            users,
            session_store,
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
    access_token, expires_in = sign_access_token(env, str(user["id"]))
    return TokenResponse(
        access_token=access_token,
        refresh_token=refresh_token,
        expires_in=expires_in,
    )


@router.post("/v1/auth/refresh", response_model=TokenResponse)
async def refresh(
    body: RefreshRequest,
    session_store: SessionRepositoryDep,
    env: EnvDep,
) -> TokenResponse:
    """Rotate a refresh token and issue a fresh token pair."""
    try:
        user_id, refresh_token = await sessions.rotate_refresh_token(
            session_store, body.refresh_token
        )
    except (InvalidRefreshTokenError, RefreshTokenReuseError) as exc:
        raise ApiError(
            401, "invalid_refresh_token", "Invalid refresh token"
        ) from exc
    access_token, expires_in = sign_access_token(env, user_id)
    return TokenResponse(
        access_token=access_token,
        refresh_token=refresh_token,
        expires_in=expires_in,
    )


@router.post("/v1/auth/logout", status_code=204)
async def logout(
    body: LogoutRequest, session_store: SessionRepositoryDep
) -> Response:
    """Revoke the session associated with a refresh token."""
    await sessions.revoke_session(session_store, body.refresh_token)
    return Response(status_code=204)


@router.post("/v1/auth/logout-all", status_code=204)
async def logout_all(
    user_id: CurrentUser, session_store: SessionRepositoryDep
) -> Response:
    """Revoke every active session for the authenticated user."""
    await sessions.revoke_all_sessions(session_store, user_id)
    return Response(status_code=204)
