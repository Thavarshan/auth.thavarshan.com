"""Routes for account registration, verification, login, and sessions.

Handlers validate transport models, delegate business rules to services, and
translate domain exceptions into the stable public API error contract.
"""

from __future__ import annotations

from typing import cast

from fastapi import APIRouter, Request, Response

from auth_thavarshan_com.api.dependencies import (
    AccessTokenServiceDep,
    AuthenticationServiceDep,
    CurrentAdmin,
    CurrentUser,
    InvitationServiceDep,
    RateLimitServiceDep,
    RegistrationServiceDep,
    SessionServiceDep,
    UserRepositoryDep,
    VerificationServiceDep,
)
from auth_thavarshan_com.contracts.errors import (
    DuplicateEmailError,
    DuplicateUsernameError,
    EmailDeliveryError,
    EmailNotVerifiedError,
    InactiveAccountError,
    InvalidCredentialsError,
    InvalidPasswordSetupTokenError,
    InvalidRefreshTokenError,
    InvalidVerificationTokenError,
    InvitationAlreadyAcceptedError,
    InvitationNotFoundError,
    RefreshTokenReuseError,
)
from auth_thavarshan_com.contracts.errors.api_error import ApiError
from auth_thavarshan_com.contracts.errors.token_error import TokenError
from auth_thavarshan_com.contracts.models import (
    CreateInvitationRequest,
    IntrospectRequest,
    IntrospectResponse,
    InvitationResponse,
    LoginRequest,
    LogoutRequest,
    MessageResponse,
    PasswordSetupRequest,
    RefreshRequest,
    RegisterRequest,
    RegisterResponse,
    TokenResponse,
    UserResponse,
    VerifyEmailRequest,
)
from auth_thavarshan_com.core.validation import normalize_email

router = APIRouter()


def _client_ip(request: Request) -> str:
    """Resolve the client address for rate limiting.

    Behind Cloudflare the client IP is ``CF-Connecting-IP``, which the
    edge sets and clients cannot spoof; client-supplied forwarding
    headers such as ``X-Forwarded-For`` are deliberately ignored. The
    ASGI client host is only a fallback for local development.
    """
    forwarded = request.headers.get("cf-connecting-ip", "").strip()
    if forwarded:
        return forwarded
    if request.client is not None:
        return request.client.host
    return "unknown"


def _rate_limited(retry_after: int) -> ApiError:
    """Build the 429 error carrying the ``Retry-After`` header."""
    return ApiError(
        429,
        "rate_limited",
        "Too many attempts; please try again later",
        headers={"Retry-After": str(retry_after)},
    )


@router.post(
    "/v1/register",
    response_model=RegisterResponse,
    status_code=201,
)
async def register(
    body: RegisterRequest,
    request: Request,
    registration_service: RegistrationServiceDep,
    rate_limiter: RateLimitServiceDep,
) -> RegisterResponse:
    """Register an unverified account and send a verification email."""
    retry_after = await rate_limiter.check_register(
        _client_ip(request), normalize_email(str(body.email))
    )
    if retry_after is not None:
        raise _rate_limited(retry_after)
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


@router.post(
    "/v1/invitations",
    response_model=InvitationResponse,
    status_code=202,
)
async def create_invitation(
    body: CreateInvitationRequest,
    request: Request,
    _admin_id: CurrentAdmin,
    invitations: InvitationServiceDep,
    rate_limiter: RateLimitServiceDep,
) -> InvitationResponse:
    """Create an account and send an administrator-issued setup link."""
    retry_after = await rate_limiter.check_invitation(_client_ip(request))
    if retry_after is not None:
        raise _rate_limited(retry_after)
    try:
        invitation_id, user, sent = await invitations.invite(
            first_name=body.first_name,
            last_name=body.last_name,
            email=normalize_email(str(body.email)),
            phone=body.phone,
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
            409, "username_in_use", "This username is already taken"
        ) from exc
    except EmailDeliveryError as exc:
        raise ApiError(
            503,
            "email_delivery_failed",
            "Invitation email could not be sent; please try again",
        ) from exc
    return InvitationResponse(
        id=invitation_id, email=str(user["email"]), email_sent=sent
    )


@router.post(
    "/v1/invitations/{invitation_id}/resend",
    response_model=InvitationResponse,
    status_code=202,
)
async def resend_invitation(
    invitation_id: str,
    request: Request,
    _admin_id: CurrentAdmin,
    invitations: InvitationServiceDep,
    rate_limiter: RateLimitServiceDep,
) -> InvitationResponse:
    """Invalidate and replace a pending invitation's setup link."""
    retry_after = await rate_limiter.check_invitation(_client_ip(request))
    if retry_after is not None:
        raise _rate_limited(retry_after)
    try:
        email, sent = await invitations.resend(invitation_id)
    except InvitationNotFoundError as exc:
        raise ApiError(
            404, "invitation_not_found", "Invitation was not found"
        ) from exc
    except InvitationAlreadyAcceptedError as exc:
        raise ApiError(
            409,
            "invitation_already_accepted",
            "Invitation has already been accepted",
        ) from exc
    except EmailDeliveryError as exc:
        raise ApiError(
            503,
            "email_delivery_failed",
            "Invitation email could not be sent; please try again",
        ) from exc
    return InvitationResponse(id=invitation_id, email=email, email_sent=sent)


@router.post("/v1/password/setup", response_model=MessageResponse)
async def setup_password(
    body: PasswordSetupRequest,
    request: Request,
    invitations: InvitationServiceDep,
    rate_limiter: RateLimitServiceDep,
) -> MessageResponse:
    """Consume an invitation link, set the password, and verify the email."""
    retry_after = await rate_limiter.check_invitation(_client_ip(request))
    if retry_after is not None:
        raise _rate_limited(retry_after)
    try:
        await invitations.setup_password(body.token, body.password)
    except InvalidPasswordSetupTokenError as exc:
        raise ApiError(
            400,
            "invalid_password_setup_token",
            "Password setup link is invalid, expired, or already used",
        ) from exc
    return MessageResponse(message="Password set and email verified")


@router.post("/v1/verify-email", response_model=MessageResponse)
async def verify_email_endpoint(
    body: VerifyEmailRequest,
    request: Request,
    verification_service: VerificationServiceDep,
    rate_limiter: RateLimitServiceDep,
) -> MessageResponse:
    """Consume a one-time email verification token."""
    retry_after = await rate_limiter.check_verify_email(_client_ip(request))
    if retry_after is not None:
        raise _rate_limited(retry_after)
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
    request: Request,
    authentication_service: AuthenticationServiceDep,
    token_service: AccessTokenServiceDep,
    rate_limiter: RateLimitServiceDep,
) -> TokenResponse:
    """Authenticate an eligible user and issue a new token pair."""
    email = normalize_email(str(body.email))
    retry_after = await rate_limiter.check_login(_client_ip(request), email)
    if retry_after is not None:
        raise _rate_limited(retry_after)
    try:
        user, refresh_token = await authentication_service.authenticate(
            email=email,
            password=body.password,
        )
    except InvalidCredentialsError as exc:
        await rate_limiter.record_login_failure(email)
        raise ApiError(
            401, "invalid_credentials", "Invalid email or password"
        ) from exc
    except InactiveAccountError as exc:
        raise ApiError(403, "account_inactive", "Account is inactive") from exc
    except EmailNotVerifiedError as exc:
        raise ApiError(
            403, "email_not_verified", "Email address is not verified"
        ) from exc
    await rate_limiter.record_login_success(email)
    access_token, expires_in = token_service.sign(
        str(user["id"]),
        int(user.get("token_version", 0)),
        user.get("roles", []),
    )
    return TokenResponse(
        access_token=access_token,
        refresh_token=refresh_token,
        expires_in=expires_in,
    )


@router.post("/v1/refresh", response_model=TokenResponse)
async def refresh(
    body: RefreshRequest,
    request: Request,
    session_service: SessionServiceDep,
    token_service: AccessTokenServiceDep,
    rate_limiter: RateLimitServiceDep,
    users: UserRepositoryDep,
) -> TokenResponse:
    """Rotate the supplied refresh token and return a new token pair."""
    retry_after = await rate_limiter.check_refresh(_client_ip(request))
    if retry_after is not None:
        raise _rate_limited(retry_after)
    try:
        user_id, refresh_token = await session_service.rotate_refresh_token(
            body.refresh_token
        )
    except (InvalidRefreshTokenError, RefreshTokenReuseError) as exc:
        raise ApiError(
            401, "invalid_refresh_token", "Invalid refresh token"
        ) from exc
    current = await users.get_public(user_id)
    version = int(current["token_version"]) if current is not None else 0
    roles = (
        cast("list[str]", current.get("roles", []))
        if current is not None
        else []
    )
    access_token, expires_in = token_service.sign(user_id, version, roles)
    return TokenResponse(
        access_token=access_token,
        refresh_token=refresh_token,
        expires_in=expires_in,
    )


@router.post("/v1/introspect", response_model=IntrospectResponse)
async def introspect(
    body: IntrospectRequest,
    request: Request,
    token_service: AccessTokenServiceDep,
    rate_limiter: RateLimitServiceDep,
    users: UserRepositoryDep,
) -> IntrospectResponse:
    """Report definitively whether an access token is currently usable.

    Signature and expiry are verified locally first, so garbage
    tokens cost no database read. A token is active only when its
    version still matches the user's current token version and the
    account exists and is active.
    """
    retry_after = await rate_limiter.check_introspect(_client_ip(request))
    if retry_after is not None:
        raise _rate_limited(retry_after)
    try:
        payload = token_service.verify(body.token)
    except TokenError:
        return IntrospectResponse(active=False)
    user_id = str(payload["sub"])
    user = await users.get_public(user_id)
    if (
        user is None
        or not int(user["is_active"])
        or int(payload.get("ver", 0)) != int(user["token_version"])
    ):
        return IntrospectResponse(active=False)
    return IntrospectResponse(
        active=True,
        sub=user_id,
        username=user.get("username"),
        ver=int(user["token_version"]),
        exp=int(payload["exp"]),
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
