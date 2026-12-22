"""Registration and input-validation tests."""

from __future__ import annotations

from typing import Any

import httpx


async def test_register_creates_unverified_user(
    client: httpx.AsyncClient,
    user_payload: dict[str, Any],
    outbox: list[tuple[str, str]],
) -> None:
    """A valid registration creates an unverified user and sends email."""
    response = await client.post("/v1/register", json=user_payload)
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["email_verification_sent"] is True
    user = body["user"]
    assert user["email"] == "ada@example.com"
    assert user["first_name"] == "Ada"
    assert user["last_name"] == "Lovelace"
    assert user["phone"] == "+14155552671"
    assert user["date_of_birth"] == "1990-01-02"
    assert user["email_verified_at"] is None
    assert user["is_active"] is True
    assert user["is_admin"] is False
    assert "password" not in user
    assert "password_hash" not in user
    assert len(outbox) == 1
    assert outbox[0][0] == "ada@example.com"


async def test_register_rejects_duplicate_email(
    client: httpx.AsyncClient, user_payload: dict[str, Any]
) -> None:
    """Email uniqueness is enforced by the database."""
    first = await client.post("/v1/register", json=user_payload)
    assert first.status_code == 201
    second = await client.post("/v1/register", json=user_payload)
    assert second.status_code == 409
    assert second.json()["error"]["code"] == "email_in_use"


async def test_register_normalizes_email_and_phone(
    client: httpx.AsyncClient, user_payload: dict[str, Any]
) -> None:
    """Email is lowercased and phone is normalized to E.164."""
    user_payload["email"] = "Ada@Example.COM"
    user_payload["phone"] = "+1 (415) 555-2671"
    response = await client.post("/v1/register", json=user_payload)
    assert response.status_code == 201, response.text
    user = response.json()["user"]
    assert user["email"] == "ada@example.com"
    assert user["phone"] == "+14155552671"


async def test_register_normalizes_names(
    client: httpx.AsyncClient, user_payload: dict[str, Any]
) -> None:
    """Names are trimmed and internal whitespace is collapsed."""
    user_payload["first_name"] = "  Ada   Augusta "
    user_payload["last_name"] = " Lovelace  "
    response = await client.post("/v1/register", json=user_payload)
    assert response.status_code == 201, response.text
    user = response.json()["user"]
    assert user["first_name"] == "Ada Augusta"
    assert user["last_name"] == "Lovelace"


async def test_register_allows_omitted_date_of_birth(
    client: httpx.AsyncClient, user_payload: dict[str, Any]
) -> None:
    """Date of birth is optional."""
    del user_payload["date_of_birth"]
    response = await client.post("/v1/register", json=user_payload)
    assert response.status_code == 201, response.text
    assert response.json()["user"]["date_of_birth"] is None


async def test_register_rejects_invalid_phone(
    client: httpx.AsyncClient, user_payload: dict[str, Any]
) -> None:
    """Phone numbers must be valid E.164 values."""
    user_payload["phone"] = "not-a-phone"
    response = await client.post("/v1/register", json=user_payload)
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_error"


async def test_register_rejects_phone_without_country_code(
    client: httpx.AsyncClient, user_payload: dict[str, Any]
) -> None:
    """Phone numbers starting with zero cannot be E.164."""
    user_payload["phone"] = "020 7946 0958"
    response = await client.post("/v1/register", json=user_payload)
    assert response.status_code == 422


async def test_register_rejects_weak_password(
    client: httpx.AsyncClient, user_payload: dict[str, Any]
) -> None:
    """Short and low-complexity passwords are rejected."""
    user_payload["password"] = "short"
    response = await client.post("/v1/register", json=user_payload)
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_error"


async def test_register_rejects_common_password(
    client: httpx.AsyncClient, user_payload: dict[str, Any]
) -> None:
    """Known common passwords are rejected."""
    user_payload["password"] = "password1234"
    response = await client.post("/v1/register", json=user_payload)
    assert response.status_code == 422


async def test_register_rejects_invalid_calendar_date(
    client: httpx.AsyncClient, user_payload: dict[str, Any]
) -> None:
    """Date of birth must be a real calendar date."""
    user_payload["date_of_birth"] = "1990-02-30"
    response = await client.post("/v1/register", json=user_payload)
    assert response.status_code == 422


async def test_register_rejects_future_date_of_birth(
    client: httpx.AsyncClient, user_payload: dict[str, Any]
) -> None:
    """Date of birth cannot be in the future."""
    user_payload["date_of_birth"] = "2999-01-01"
    response = await client.post("/v1/register", json=user_payload)
    assert response.status_code == 422


async def test_register_rejects_empty_name(
    client: httpx.AsyncClient, user_payload: dict[str, Any]
) -> None:
    """First and last names are required."""
    user_payload["first_name"] = "   "
    response = await client.post("/v1/register", json=user_payload)
    assert response.status_code == 422


async def test_validation_errors_do_not_echo_passwords(
    client: httpx.AsyncClient, user_payload: dict[str, Any]
) -> None:
    """Validation responses never echo submitted secrets."""
    user_payload["password"] = "weak-secret-value"
    response = await client.post("/v1/register", json=user_payload)
    assert response.status_code == 422
    assert "weak-secret-value" not in response.text


async def test_register_rolls_back_when_email_fails(
    client: httpx.AsyncClient,
    user_payload: dict[str, Any],
    env: Any,
    monkeypatch: Any,
) -> None:
    """A failed verification email removes the just-created account."""
    from auth_thavarshan_com.contracts.errors import EmailDeliveryError
    from auth_thavarshan_com.services import email_delivery

    async def fail_send(env: Any, *, to_email: str, token: str) -> bool:
        raise EmailDeliveryError("provider unavailable")

    monkeypatch.setattr(email_delivery, "send_verification_email", fail_send)
    response = await client.post("/v1/register", json=user_payload)
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "email_delivery_failed"
    row = env.DB.connection.execute(
        "SELECT COUNT(*) AS count FROM users"
    ).fetchone()
    assert row["count"] == 0


async def test_register_maps_unique_constraint_race(
    env: Any, user_payload: dict[str, Any], monkeypatch: Any
) -> None:
    """A database uniqueness race is still reported as a duplicate email."""
    import pytest

    from auth_thavarshan_com.contracts.errors import DuplicateEmailError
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

    lookups = {"count": 0}

    async def racing_user(self: Any, email: str) -> dict[str, str] | None:
        # The pre-insert check misses the concurrent registration, but the
        # service's re-check after the unique violation finds it.
        lookups["count"] += 1
        if lookups["count"] == 1:
            return None
        return {"id": "already-exists"}

    async def conflict(self: Any, **kwargs: Any) -> str:
        raise Exception("UNIQUE constraint failed: users.email")

    monkeypatch.setattr(D1UserRepository, "find_by_email", racing_user)
    monkeypatch.setattr(D1UserRepository, "create", conflict)
    with pytest.raises(DuplicateEmailError):
        await RegistrationService(
            D1UserRepository(env.DB),
            D1VerificationRepository(env.DB),
            ResendEmailSender(env),
            _LOCAL_PASSWORD_HASHER,
        ).register(
            first_name=user_payload["first_name"],
            last_name=user_payload["last_name"],
            email=user_payload["email"],
            phone=user_payload["phone"],
            password=user_payload["password"],
            date_of_birth=None,
        )


async def test_register_detects_missing_user_after_insert(
    env: Any, user_payload: dict[str, Any], monkeypatch: Any
) -> None:
    """An inconsistent read after insert is treated as an internal error."""
    import pytest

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

    async def missing(self: Any, user_id: str) -> None:
        return None

    monkeypatch.setattr(D1UserRepository, "get_public", missing)
    with pytest.raises(RuntimeError):
        await RegistrationService(
            D1UserRepository(env.DB),
            D1VerificationRepository(env.DB),
            ResendEmailSender(env),
            _LOCAL_PASSWORD_HASHER,
        ).register(
            first_name=user_payload["first_name"],
            last_name=user_payload["last_name"],
            email=user_payload["email"],
            phone=user_payload["phone"],
            password=user_payload["password"],
            date_of_birth=None,
        )
