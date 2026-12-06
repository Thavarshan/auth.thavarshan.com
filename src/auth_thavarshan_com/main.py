"""FastAPI application for auth.thavarshan.com."""

from __future__ import annotations

import logging
from datetime import date  # noqa: TC003
from typing import Annotated, Any, Literal

from fastapi import Depends, FastAPI, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import (
    BaseModel,
    ConfigDict,
    EmailStr,
    Field,
    field_validator,
    model_validator,
)

from auth_thavarshan_com.auth import (
    DuplicateEmailError,
    EmailDeliveryError,
    EmailNotVerifiedError,
    InactiveAccountError,
    InvalidCredentialsError,
    InvalidRefreshTokenError,
    InvalidVerificationTokenError,
    RefreshTokenReuseError,
    authenticate,
    register_user,
    revoke_all_sessions,
    revoke_session,
    rotate_refresh_token,
    verify_email,
)
from auth_thavarshan_com.database import (
    MAX_CONTENT_LENGTH,
    env_value,
    get_db,
    get_env,
    now_iso,
)
from auth_thavarshan_com.passwords import validate_password_strength
from auth_thavarshan_com.tokens import (
    TokenError,
    build_jwks,
    sign_access_token,
    verify_access_token,
)
from auth_thavarshan_com.users import (
    delete_user,
    get_public_user,
    normalize_email,
    normalize_name,
    normalize_phone,
    update_user_profile,
    validate_date_of_birth,
)

logger = logging.getLogger(__name__)

app = FastAPI(
    title="auth.thavarshan.com",
    version="1.1.0",
    docs_url=None,
    redoc_url=None,
    openapi_url=None,
)


class ApiError(Exception):
    """An error that is safe to return to an API client."""

    def __init__(self, status_code: int, code: str, message: str) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message


class RegisterRequest(BaseModel):
    """Registration input."""

    model_config = ConfigDict(extra="forbid")

    first_name: str = Field(min_length=1, max_length=100)
    last_name: str = Field(min_length=1, max_length=100)
    email: EmailStr
    phone: str = Field(min_length=1, max_length=32)
    password: str = Field(min_length=1, max_length=128)
    date_of_birth: date | None = None

    @field_validator("first_name", "last_name")
    @classmethod
    def _validate_name(cls, value: str) -> str:
        return normalize_name(value)

    @field_validator("phone")
    @classmethod
    def _validate_phone(cls, value: str) -> str:
        return normalize_phone(value)

    @field_validator("password")
    @classmethod
    def _validate_password(cls, value: str) -> str:
        return validate_password_strength(value)

    @field_validator("date_of_birth")
    @classmethod
    def _validate_date_of_birth(cls, value: date | None) -> date | None:
        return validate_date_of_birth(value)


class UpdateProfileRequest(BaseModel):
    """Self-service profile update input."""

    model_config = ConfigDict(extra="forbid")

    first_name: str | None = Field(default=None, min_length=1, max_length=100)
    last_name: str | None = Field(default=None, min_length=1, max_length=100)
    phone: str | None = Field(default=None, min_length=1, max_length=32)
    date_of_birth: date | None = None

    @field_validator("first_name", "last_name")
    @classmethod
    def _validate_name(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return normalize_name(value)

    @field_validator("phone")
    @classmethod
    def _validate_phone(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return normalize_phone(value)

    @field_validator("date_of_birth")
    @classmethod
    def _validate_date_of_birth(cls, value: date | None) -> date | None:
        return validate_date_of_birth(value)

    @model_validator(mode="after")
    def _validate_patch(self) -> UpdateProfileRequest:
        if not self.model_fields_set:
            raise ValueError("At least one profile field must be provided")
        for field in ("first_name", "last_name", "phone"):
            if field in self.model_fields_set and getattr(self, field) is None:
                raise ValueError(f"{field} must not be null")
        return self


class LoginRequest(BaseModel):
    """Login input."""

    model_config = ConfigDict(extra="forbid")

    email: EmailStr
    password: str = Field(min_length=1, max_length=256)


class VerifyEmailRequest(BaseModel):
    """Email verification input."""

    model_config = ConfigDict(extra="forbid")

    token: str = Field(min_length=16, max_length=512)


class RefreshRequest(BaseModel):
    """Refresh-token input."""

    model_config = ConfigDict(extra="forbid")

    refresh_token: str = Field(min_length=16, max_length=512)


class LogoutRequest(BaseModel):
    """Logout input."""

    model_config = ConfigDict(extra="forbid")

    refresh_token: str = Field(min_length=16, max_length=512)


class UserResponse(BaseModel):
    """Public user profile."""

    id: str
    first_name: str
    last_name: str
    email: EmailStr
    phone: str
    date_of_birth: date | None
    is_active: bool
    is_admin: bool
    email_verified_at: str | None
    phone_verified_at: str | None
    last_login_at: str | None
    created_at: str
    updated_at: str


class RegisterResponse(BaseModel):
    """Registration result."""

    user: UserResponse
    email_verification_sent: bool


class TokenResponse(BaseModel):
    """Issued access and refresh tokens."""

    access_token: str
    refresh_token: str
    token_type: Literal["Bearer"] = "Bearer"  # noqa: S105
    expires_in: int


class MessageResponse(BaseModel):
    """A simple success message."""

    message: str


class HealthResponse(BaseModel):
    """Health check result."""

    status: str


def _error_payload(
    code: str, message: str, fields: list[dict[str, str]] | None = None
) -> dict[str, Any]:
    error: dict[str, Any] = {"code": code, "message": message}
    if fields is not None:
        error["fields"] = fields
    return {"error": error}


def _apply_security_headers(response: Response) -> None:
    headers = response.headers
    if "cache-control" not in headers:
        headers["Cache-Control"] = "no-store"
    headers["X-Content-Type-Options"] = "nosniff"
    headers["X-Frame-Options"] = "DENY"
    headers["Referrer-Policy"] = "no-referrer"
    headers["Content-Security-Policy"] = (
        "default-src 'none'; frame-ancestors 'none'"
    )
    headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"


def _cors_origins(env: Any) -> set[str]:
    raw = env_value(env, "CORS_ALLOW_ORIGINS", "") or ""
    return {item.strip() for item in raw.split(",") if item.strip()}


def _apply_cors(response: Response, origin: str) -> None:
    headers = response.headers
    headers["Access-Control-Allow-Origin"] = origin
    headers["Vary"] = "Origin"
    headers["Access-Control-Allow-Headers"] = "Authorization, Content-Type"
    headers["Access-Control-Allow-Methods"] = (
        "GET, POST, PATCH, DELETE, OPTIONS"
    )
    headers["Access-Control-Max-Age"] = "600"


@app.middleware("http")
async def security_middleware(request: Request, call_next: Any) -> Response:
    """Enforce body limits, CORS, and baseline security headers."""
    content_length = request.headers.get("content-length")
    if content_length is not None:
        try:
            too_large = int(content_length) > MAX_CONTENT_LENGTH
        except ValueError:
            too_large = True
        if too_large:
            response = JSONResponse(
                status_code=413,
                content=_error_payload(
                    "payload_too_large", "Request body is too large"
                ),
            )
            _apply_security_headers(response)
            return response
    if request.method in {"POST", "PUT", "PATCH"}:
        body = bytearray()
        async for chunk in request.stream():
            body.extend(chunk)
            if len(body) > MAX_CONTENT_LENGTH:
                response = JSONResponse(
                    status_code=413,
                    content=_error_payload(
                        "payload_too_large", "Request body is too large"
                    ),
                )
                _apply_security_headers(response)
                return response
        # Starlette caches the body here so downstream handlers can read it.
        request._body = bytes(body)  # type: ignore[attr-defined]
    env = request.scope.get("env")
    origin = request.headers.get("origin")
    allowed = _cors_origins(env)
    if request.method == "OPTIONS":
        response = Response(status_code=204)
        if origin and origin in allowed:
            _apply_cors(response, origin)
        _apply_security_headers(response)
        return response
    response = await call_next(request)
    if origin and origin in allowed:
        _apply_cors(response, origin)
    _apply_security_headers(response)
    return response


@app.exception_handler(ApiError)
async def api_error_handler(request: Request, exc: ApiError) -> JSONResponse:
    """Render a safe, consistent API error."""
    return JSONResponse(
        status_code=exc.status_code,
        content=_error_payload(exc.code, exc.message),
    )


@app.exception_handler(RequestValidationError)
async def validation_error_handler(
    request: Request, exc: RequestValidationError
) -> JSONResponse:
    """Render sanitized request validation errors."""
    fields: list[dict[str, str]] = []
    for error in exc.errors()[:20]:
        location = [
            str(part) for part in error.get("loc", ()) if part != "body"
        ]
        fields.append(
            {
                "field": ".".join(location) or "body",
                "message": str(error.get("msg", "Invalid value")),
            }
        )
    return JSONResponse(
        status_code=422,
        content=_error_payload(
            "validation_error", "Request validation failed", fields
        ),
    )


@app.exception_handler(Exception)
async def unhandled_error_handler(
    request: Request, exc: Exception
) -> JSONResponse:
    """Render a generic error without leaking internals."""
    logger.error("Unhandled error: %s", type(exc).__name__)
    return JSONResponse(
        status_code=500,
        content=_error_payload("internal_error", "Internal server error"),
    )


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


async def _load_active_user(request: Request, user_id: str) -> dict[str, Any]:
    """Load the authenticated user and reject missing or inactive accounts."""
    user = await get_public_user(get_db(request), user_id)
    if user is None:
        raise ApiError(401, "invalid_token", "Invalid or expired access token")
    if not int(user["is_active"]):
        raise ApiError(403, "account_inactive", "Account is inactive")
    return user


@app.get("/health", response_model=HealthResponse)
async def health() -> HealthResponse:
    """Return a lightweight liveness response."""
    return HealthResponse(status="ok")


@app.post(
    "/v1/auth/register",
    response_model=RegisterResponse,
    status_code=201,
)
async def register(request: Request, body: RegisterRequest) -> RegisterResponse:
    """Register an unverified account and send a verification email."""
    try:
        user, sent = await register_user(
            get_db(request),
            get_env(request),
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


@app.post("/v1/auth/verify-email", response_model=MessageResponse)
async def verify_email_endpoint(
    request: Request, body: VerifyEmailRequest
) -> MessageResponse:
    """Consume an email verification token."""
    try:
        await verify_email(get_db(request), body.token)
    except InvalidVerificationTokenError as exc:
        raise ApiError(
            400,
            "invalid_verification_token",
            "Verification token is invalid or expired",
        ) from exc
    return MessageResponse(message="Email verified")


@app.post("/v1/auth/login", response_model=TokenResponse)
async def login(request: Request, body: LoginRequest) -> TokenResponse:
    """Authenticate a user and issue a token pair."""
    try:
        user, refresh_token = await authenticate(
            get_db(request),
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
    access_token, expires_in = sign_access_token(
        get_env(request), str(user["id"])
    )
    return TokenResponse(
        access_token=access_token,
        refresh_token=refresh_token,
        expires_in=expires_in,
    )


@app.post("/v1/auth/refresh", response_model=TokenResponse)
async def refresh(request: Request, body: RefreshRequest) -> TokenResponse:
    """Rotate a refresh token and issue a fresh token pair."""
    try:
        user_id, refresh_token = await rotate_refresh_token(
            get_db(request), body.refresh_token
        )
    except (InvalidRefreshTokenError, RefreshTokenReuseError) as exc:
        raise ApiError(
            401, "invalid_refresh_token", "Invalid refresh token"
        ) from exc
    access_token, expires_in = sign_access_token(get_env(request), user_id)
    return TokenResponse(
        access_token=access_token,
        refresh_token=refresh_token,
        expires_in=expires_in,
    )


@app.post("/v1/auth/logout", status_code=204)
async def logout(request: Request, body: LogoutRequest) -> Response:
    """Revoke the session associated with a refresh token."""
    await revoke_session(get_db(request), body.refresh_token)
    return Response(status_code=204)


@app.post("/v1/auth/logout-all", status_code=204)
async def logout_all(request: Request, user_id: CurrentUser) -> Response:
    """Revoke every active session for the authenticated user."""
    await revoke_all_sessions(get_db(request), user_id)
    return Response(status_code=204)


@app.get("/v1/auth/me", response_model=UserResponse)
async def me(request: Request, user_id: CurrentUser) -> UserResponse:
    """Return the authenticated user's public profile."""
    user = await _load_active_user(request, user_id)
    return UserResponse(**user)


@app.patch("/v1/auth/me", response_model=UserResponse)
async def update_me(
    request: Request,
    body: UpdateProfileRequest,
    user_id: CurrentUser,
) -> UserResponse:
    """Update the authenticated user's mutable profile fields."""
    await _load_active_user(request, user_id)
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
    user = await update_user_profile(
        get_db(request), user_id, updates, now=now_iso()
    )
    if user is None:
        raise ApiError(401, "invalid_token", "Invalid or expired access token")
    return UserResponse(**user)


@app.delete("/v1/auth/me", status_code=204)
async def delete_me(request: Request, user_id: CurrentUser) -> Response:
    """Permanently delete the authenticated user's account."""
    user = await _load_active_user(request, user_id)
    if int(user["is_admin"]):
        raise ApiError(
            403, "admin_protected", "Admin accounts cannot be deleted"
        )
    try:
        await delete_user(get_db(request), user_id)
    except Exception as exc:
        if "Cannot delete" in str(exc):
            raise ApiError(
                403, "admin_protected", "Admin accounts cannot be deleted"
            ) from exc
        raise
    return Response(status_code=204)


@app.get("/.well-known/jwks.json")
async def jwks(request: Request) -> JSONResponse:
    """Publish the Ed25519 public keys used to verify access tokens."""
    return JSONResponse(
        content=build_jwks(get_env(request)),
        headers={"Cache-Control": "public, max-age=300"},
    )
