"""Security-focused tests."""

from __future__ import annotations

from collections.abc import AsyncIterator
from typing import Any

import httpx
import jwt
import pytest

from auth_thavarshan_com import main
from auth_thavarshan_com.api import providers as api_providers
from auth_thavarshan_com.core import passwords
from auth_thavarshan_com.security import tokens
from conftest import EnvMiddleware, LocalPasswordHasher


async def test_password_hashes_are_argon2id_and_salted() -> None:
    """The test hasher mirrors Argonaut's PHC format and fresh salts."""
    hasher = LocalPasswordHasher()
    first = await hasher.hash_password("Str0ng-Passw0rd!2026")
    second = await hasher.hash_password("Str0ng-Passw0rd!2026")
    assert first.startswith("$argon2id$")
    assert first != second
    assert await hasher.verify_password("Str0ng-Passw0rd!2026", first)
    assert not await hasher.verify_password("wrong-password", first)


async def test_unknown_account_dummy_check_never_matches() -> None:
    """Argonaut's null-hash timing check cannot authenticate an account."""
    assert not await LocalPasswordHasher().verify_password(
        "Str0ng-Passw0rd!2026", None
    )


async def test_access_token_contains_no_personal_data(env: Any) -> None:
    """JWT claims contain identifiers and timestamps only."""
    token, _ = tokens.sign_access_token(env, "user-123")
    payload = jwt.decode(token, options={"verify_signature": False})
    for forbidden in ("email", "phone", "date_of_birth", "password"):
        assert forbidden not in payload
    assert payload["sub"] == "user-123"


async def test_security_headers_are_present(
    client: httpx.AsyncClient,
) -> None:
    """Every response carries baseline security headers."""
    response = await client.get("/health")
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["x-frame-options"] == "DENY"
    assert response.headers["referrer-policy"] == "no-referrer"
    assert response.headers["cache-control"] == "no-store"
    assert "strict-transport-security" in response.headers


async def test_cors_allows_configured_origin(
    client: httpx.AsyncClient,
) -> None:
    """Preflight requests from configured origins are allowed."""
    response = await client.options(
        "/v1/login",
        headers={
            "Origin": "https://app.example.com",
            "Access-Control-Request-Method": "POST",
        },
    )
    assert response.status_code == 204
    assert (
        response.headers["access-control-allow-origin"]
        == "https://app.example.com"
    )
    assert "Authorization" in response.headers["access-control-allow-headers"]
    methods = response.headers["access-control-allow-methods"]
    assert "PUT" in methods
    assert "PATCH" in methods
    assert "DELETE" in methods


async def test_cors_rejects_unconfigured_origin(
    client: httpx.AsyncClient,
) -> None:
    """Origins not explicitly configured receive no CORS permission."""
    response = await client.options(
        "/v1/login",
        headers={
            "Origin": "https://evil.example",
            "Access-Control-Request-Method": "POST",
        },
    )
    assert response.status_code == 204
    assert "access-control-allow-origin" not in response.headers


async def test_oversized_body_is_rejected(
    client: httpx.AsyncClient,
) -> None:
    """Requests above the configured body limit are refused."""
    response = await client.post(
        "/v1/register",
        content=b"x" * 20_000,
        headers={"Content-Type": "application/json"},
    )
    assert response.status_code == 413
    assert response.json()["error"]["code"] == "payload_too_large"


async def test_unhandled_errors_do_not_leak_internals(
    env: Any,
    verified_user: Any,
    login_user: Any,
    user_payload: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Unexpected failures return a generic message."""
    transport = httpx.ASGITransport(
        app=EnvMiddleware(main.app, env),  # type: ignore[arg-type]
        raise_app_exceptions=False,
    )
    async with httpx.AsyncClient(
        transport=transport, base_url="http://testserver"
    ) as client:
        await verified_user()
        login = await login_user(
            user_payload["email"], user_payload["password"]
        )
        access_token = login.json()["access_token"]

        def broken_db(request: Any) -> Any:
            raise RuntimeError("secret database detail")

        monkeypatch.setattr(api_providers, "get_db", broken_db)
        response = await client.get(
            "/v1/me",
            headers={"Authorization": f"Bearer {access_token}"},
        )
    assert response.status_code == 500
    assert response.json()["error"]["code"] == "internal_error"
    assert "secret database detail" not in response.text


async def test_inactive_user_cannot_read_profile(
    client: httpx.AsyncClient,
    user_payload: dict[str, Any],
    verified_user: Any,
    login_user: Any,
    env: Any,
) -> None:
    """Deactivation blocks profile access even with a valid token."""
    await verified_user()
    login = await login_user(user_payload["email"], user_payload["password"])
    access_token = login.json()["access_token"]
    env.DB.connection.execute("UPDATE users SET is_active = 0")
    response = await client.get(
        "/v1/me",
        headers={"Authorization": f"Bearer {access_token}"},
    )
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "account_inactive"


def test_user_validation_helpers() -> None:
    """User normalization rejects malformed values."""
    from datetime import date, timedelta

    from auth_thavarshan_com.core import validation

    assert validation.normalize_phone("+1 (415) 555-2671") == "+14155552671"
    assert validation.validate_date_of_birth(None) is None
    assert validation.is_unique_violation(Exception("UNIQUE constraint failed"))
    assert not validation.is_unique_violation(Exception("other error"))
    with pytest.raises(ValueError):
        validation.normalize_name("")
    with pytest.raises(ValueError):
        validation.normalize_name("x" * 101)
    with pytest.raises(ValueError):
        validation.normalize_name("a\x00b")
    with pytest.raises(ValueError):
        validation.normalize_phone("not-a-phone")
    with pytest.raises(ValueError):
        validation.normalize_phone("+123")
    with pytest.raises(ValueError):
        validation.normalize_phone("0123456789")
    with pytest.raises(ValueError):
        validation.validate_date_of_birth(date.today() + timedelta(days=1))
    with pytest.raises(ValueError):
        validation.validate_date_of_birth(date(1899, 1, 1))


def test_password_length_upper_bound() -> None:
    """Overlong passwords are rejected."""
    with pytest.raises(ValueError):
        passwords.validate_password_strength("Aa1!" + "x" * 125)


def test_database_environment_helpers() -> None:
    """Environment and D1 helpers handle bindings and fallbacks."""
    from types import SimpleNamespace

    from auth_thavarshan_com.api import dependencies
    from auth_thavarshan_com.core import environment
    from auth_thavarshan_com.db import d1

    assert environment.env_value({"A": " x "}, "A") == "x"
    assert environment.env_value(SimpleNamespace(A=1), "A") == "1"
    assert environment.env_value({}, "A", "default") == "default"
    assert environment.env_value({"A": ""}, "A", "default") == "default"
    with pytest.raises(RuntimeError):
        dependencies.get_env(
            SimpleNamespace(scope={})  # type: ignore[arg-type]
        )
    with pytest.raises(RuntimeError):
        dependencies.get_db(
            SimpleNamespace(scope={"env": {}})  # type: ignore[arg-type]
        )

    class Proxy:
        def to_py(self) -> dict[str, int]:
            return {"a": 1}

    assert d1.to_python(Proxy()) == {"a": 1}
    assert d1.to_python(None) is None
    assert d1.to_python(3) == 3
    assert d1.result_changes(SimpleNamespace(meta={"changes": 2})) == 2
    assert d1.result_changes(SimpleNamespace(meta=None)) == 0
    assert d1.result_changes(SimpleNamespace()) == 0


async def test_fetch_all_and_batch_helpers(env: Any) -> None:
    """The D1 helper wrappers return Python data structures."""
    from auth_thavarshan_com.db import d1

    rows = await d1.fetch_all(env.DB, "SELECT 1 AS x")
    assert rows == [{"x": 1}]
    results = await d1.execute_batch(env.DB, [env.DB.prepare("SELECT 1 AS x")])
    assert results[0].results == [{"x": 1}]


async def test_email_dev_mode_is_honest() -> None:
    """Development mode returns False instead of claiming delivery."""
    from types import SimpleNamespace

    from conftest import REAL_SEND_VERIFICATION_EMAIL

    sent = await REAL_SEND_VERIFICATION_EMAIL(
        SimpleNamespace(ENVIRONMENT="development"),
        to_email="ada@example.com",
        token="token-value",
    )
    assert sent is False


async def test_email_requires_configuration_in_production() -> None:
    """Production refuses to pretend an email was sent."""
    from types import SimpleNamespace

    from auth_thavarshan_com.contracts.errors import EmailDeliveryError
    from conftest import REAL_SEND_VERIFICATION_EMAIL

    with pytest.raises(EmailDeliveryError):
        await REAL_SEND_VERIFICATION_EMAIL(
            SimpleNamespace(ENVIRONMENT="production"),
            to_email="ada@example.com",
            token="token-value",
        )


async def test_email_configured_posts_to_provider(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Configured delivery builds a Resend payload and posts it."""
    from types import SimpleNamespace

    from auth_thavarshan_com.services import email_delivery as email_module
    from conftest import REAL_SEND_VERIFICATION_EMAIL

    calls: list[tuple[str, dict[str, Any]]] = []

    async def fake_post(api_key: str, payload: dict[str, Any]) -> None:
        calls.append((api_key, payload))

    monkeypatch.setattr(email_module, "_post_resend", fake_post)
    sent = await REAL_SEND_VERIFICATION_EMAIL(
        SimpleNamespace(
            ENVIRONMENT="production",
            RESEND_API_KEY="re_test",
            EMAIL_FROM="auth@example.com",
        ),
        to_email="ada@example.com",
        token="token-value",
    )
    assert sent is True
    assert calls[0][0] == "re_test"
    assert calls[0][1]["to"] == ["ada@example.com"]
    assert "token=token-value" in calls[0][1]["text"]


async def test_post_resend_falls_back_to_stdlib(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """On CPython the Workers fetch import falls back to urllib."""
    from auth_thavarshan_com.services import email_delivery as email_module

    calls: list[str] = []

    def fake_stdlib(api_key: str, payload: dict[str, Any]) -> None:
        calls.append(api_key)

    monkeypatch.setattr(email_module, "_post_resend_stdlib", fake_stdlib)
    await email_module._post_resend("re_test", {"to": []})
    assert calls == ["re_test"]


def test_resend_stdlib_handles_success_and_failure(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The urllib fallback handles both success and provider failures."""
    from auth_thavarshan_com.services import email_delivery as email_module

    class FakeResponse:
        def __init__(self, status: int) -> None:
            """Create a response with the given status code."""
            self.status = status

        def __enter__(self) -> FakeResponse:
            return self

        def __exit__(self, *args: Any) -> None:
            return None

    def successful_urlopen(request: Any, timeout: float) -> FakeResponse:
        return FakeResponse(200)

    monkeypatch.setattr(email_module, "urlopen", successful_urlopen)
    email_module._post_resend_stdlib("re_test", {"to": []})

    def failing_urlopen(request: Any, timeout: float) -> FakeResponse:
        return FakeResponse(500)

    monkeypatch.setattr(email_module, "urlopen", failing_urlopen)
    with pytest.raises(email_module.EmailDeliveryError):
        email_module._post_resend_stdlib("re_test", {"to": []})

    def explode(request: Any, timeout: int) -> Any:
        raise OSError("network down")

    monkeypatch.setattr(email_module, "urlopen", explode)
    with pytest.raises(email_module.EmailDeliveryError):
        email_module._post_resend_stdlib("re_test", {"to": []})


async def test_oversized_streamed_body_is_rejected(
    client: httpx.AsyncClient,
) -> None:
    """Bodies without a reliable Content-Length are still bounded."""

    async def chunks() -> AsyncIterator[bytes]:
        yield b"x" * 10_000
        yield b"x" * 10_000

    response = await client.post(
        "/v1/register",
        content=chunks(),
        headers={"Content-Type": "application/json"},
    )
    assert response.status_code == 413
    assert response.json()["error"]["code"] == "payload_too_large"


async def test_post_resend_wraps_workers_fetch_errors(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Worker fetch failures become email delivery errors."""
    from types import SimpleNamespace

    from auth_thavarshan_com.services import email_delivery as email_module

    async def failing_fetch(*args: Any, **kwargs: Any) -> Any:
        raise OSError("network down")

    def fake_import_module(name: str) -> SimpleNamespace:
        return SimpleNamespace(fetch=failing_fetch)

    monkeypatch.setattr(
        email_module.importlib,
        "import_module",
        fake_import_module,
    )
    with pytest.raises(email_module.EmailDeliveryError):
        await email_module._post_resend("re_test", {"to": []})


async def test_registration_rolls_back_when_token_insert_fails(
    env: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A failed verification-token insert removes the new user."""
    from auth_thavarshan_com.repositories import (
        d1_verification_repository as verification_repo,
    )
    from auth_thavarshan_com.repositories.d1_user_repository import (
        D1UserRepository,
    )
    from auth_thavarshan_com.repositories.d1_verification_repository import (
        D1VerificationRepository,
    )
    from auth_thavarshan_com.services.registration import (
        RegistrationService,
    )
    from auth_thavarshan_com.services.resend_email_sender import (
        ResendEmailSender,
    )
    from conftest import _LOCAL_PASSWORD_HASHER

    real_execute = verification_repo.execute

    async def failing_execute(db: Any, query: str, params: Any = ()) -> Any:
        if "email_verification_tokens" in query:
            raise RuntimeError("token insert failed")
        return await real_execute(db, query, params)

    monkeypatch.setattr(verification_repo, "execute", failing_execute)
    with pytest.raises(RuntimeError):
        await RegistrationService(
            D1UserRepository(env.DB),
            D1VerificationRepository(env.DB),
            ResendEmailSender(env),
            _LOCAL_PASSWORD_HASHER,
        ).register(
            first_name="Ada",
            last_name="Lovelace",
            email="ada@example.com",
            phone="+14155552671",
            password="Str0ng-Passw0rd!2026",
            date_of_birth=None,
        )
    row = env.DB.connection.execute(
        "SELECT COUNT(*) AS count FROM users"
    ).fetchone()
    assert row["count"] == 0


async def test_cors_header_is_added_to_normal_responses(
    client: httpx.AsyncClient,
) -> None:
    """Simple cross-origin requests receive the CORS origin header."""
    response = await client.get(
        "/health", headers={"Origin": "https://app.example.com"}
    )
    assert (
        response.headers["access-control-allow-origin"]
        == "https://app.example.com"
    )


async def test_me_rejects_deleted_user(
    client: httpx.AsyncClient,
    user_payload: dict[str, Any],
    verified_user: Any,
    login_user: Any,
    env: Any,
) -> None:
    """A valid token for a deleted user is rejected by /me."""
    await verified_user()
    login = await login_user(user_payload["email"], user_payload["password"])
    access_token = login.json()["access_token"]
    env.DB.connection.execute("DELETE FROM users")
    response = await client.get(
        "/v1/me",
        headers={"Authorization": f"Bearer {access_token}"},
    )
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "invalid_token"


async def test_refresh_detects_atomic_race(
    env: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A zero-row rotation is treated as refresh-token reuse."""
    from auth_thavarshan_com.contracts.errors import RefreshTokenReuseError
    from auth_thavarshan_com.repositories import (
        d1_session_repository as session_repo,
    )
    from auth_thavarshan_com.repositories.d1_session_repository import (
        D1SessionRepository,
    )
    from auth_thavarshan_com.services.sessions import SessionService
    from conftest import LocalResult

    async def fake_fetch(
        db: Any, query: str, params: Any = ()
    ) -> dict[str, Any]:
        return {
            "id": "old",
            "user_id": "user",
            "family_id": "family",
            "expires_at": "2999-01-01T00:00:00Z",
            "revoked_at": None,
            "is_active": 1,
        }

    async def fake_batch(db: Any, statements: Any) -> list[LocalResult]:
        return [LocalResult(results=[], meta={"changes": 0})]

    revoked: list[str] = []

    async def fake_revoke(self: Any, family_id: str, now: str) -> None:
        revoked.append(family_id)

    monkeypatch.setattr(session_repo, "fetch_one", fake_fetch)
    monkeypatch.setattr(session_repo, "execute_batch", fake_batch)
    monkeypatch.setattr(D1SessionRepository, "revoke_family", fake_revoke)
    with pytest.raises(RefreshTokenReuseError):
        await SessionService(D1SessionRepository(env.DB)).rotate_refresh_token(
            "x" * 32
        )
    assert revoked == ["family"]


async def test_verify_email_detects_atomic_race(
    env: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A zero-row verification update is treated as an invalid token."""
    from auth_thavarshan_com.contracts.errors import (
        InvalidVerificationTokenError,
    )
    from auth_thavarshan_com.repositories import (
        d1_verification_repository as verification_repo,
    )
    from auth_thavarshan_com.repositories.d1_verification_repository import (
        D1VerificationRepository,
    )
    from auth_thavarshan_com.services.verification import (
        VerificationService,
    )
    from conftest import LocalResult

    async def fake_fetch(
        db: Any, query: str, params: Any = ()
    ) -> dict[str, Any]:
        return {
            "id": "token",
            "user_id": "user",
            "expires_at": "2999-01-01T00:00:00Z",
            "used_at": None,
        }

    async def fake_batch(db: Any, statements: Any) -> list[LocalResult]:
        return [LocalResult(results=[], meta={"changes": 0})]

    monkeypatch.setattr(verification_repo, "fetch_one", fake_fetch)
    monkeypatch.setattr(verification_repo, "execute_batch", fake_batch)
    with pytest.raises(InvalidVerificationTokenError):
        await VerificationService(
            D1VerificationRepository(env.DB)
        ).verify_email("x" * 32)
