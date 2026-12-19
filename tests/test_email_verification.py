"""Email verification tests."""

from __future__ import annotations

from typing import Any

import httpx

from auth_thavarshan_com.repositories.d1_verification_repository import (
    D1VerificationRepository,
)
from auth_thavarshan_com.security.tokens import hash_token


async def test_verify_email_succeeds_and_allows_login(
    client: httpx.AsyncClient,
    user_payload: dict[str, Any],
    outbox: list[tuple[str, str]],
    login_user: Any,
) -> None:
    """A valid token verifies the email and unlocks login."""
    registered = await client.post("/v1/register", json=user_payload)
    assert registered.status_code == 201
    token = outbox[-1][1]
    assert token not in registered.text

    response = await client.post("/v1/verify-email", json={"token": token})
    assert response.status_code == 200, response.text
    assert response.json() == {"message": "Email verified"}

    login = await login_user(user_payload["email"], user_payload["password"])
    assert login.status_code == 200, login.text


async def test_verification_token_is_stored_hashed(
    client: httpx.AsyncClient,
    user_payload: dict[str, Any],
    outbox: list[tuple[str, str]],
    env: Any,
) -> None:
    """Only a SHA-256 hash of the verification token is persisted."""
    await client.post("/v1/register", json=user_payload)
    raw = outbox[-1][1]
    row = env.DB.connection.execute(
        "SELECT token_hash FROM email_verification_tokens"
    ).fetchone()
    assert row["token_hash"] == hash_token(raw)
    assert row["token_hash"] != raw


async def test_verify_email_rejects_unknown_token(
    client: httpx.AsyncClient,
) -> None:
    """Unknown verification tokens are rejected."""
    response = await client.post(
        "/v1/verify-email",
        json={"token": "x" * 32},
    )
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "invalid_verification_token"


async def test_verify_email_token_is_single_use(
    client: httpx.AsyncClient,
    user_payload: dict[str, Any],
    outbox: list[tuple[str, str]],
) -> None:
    """A verification token cannot be used twice."""
    await client.post("/v1/register", json=user_payload)
    token = outbox[-1][1]
    first = await client.post("/v1/verify-email", json={"token": token})
    assert first.status_code == 200
    second = await client.post("/v1/verify-email", json={"token": token})
    assert second.status_code == 400


async def test_verify_email_rejects_expired_token(
    client: httpx.AsyncClient,
    user_payload: dict[str, Any],
    outbox: list[tuple[str, str]],
    env: Any,
) -> None:
    """Expired verification tokens are rejected."""
    await client.post("/v1/register", json=user_payload)
    token = outbox[-1][1]
    env.DB.connection.execute(
        "UPDATE email_verification_tokens SET expires_at = ?",
        ("2000-01-01T00:00:00Z",),
    )
    response = await client.post("/v1/verify-email", json={"token": token})
    assert response.status_code == 400


async def test_verify_email_marks_user_verified(
    client: httpx.AsyncClient,
    user_payload: dict[str, Any],
    outbox: list[tuple[str, str]],
    env: Any,
) -> None:
    """Successful verification records a timestamp on the user."""
    await client.post("/v1/register", json=user_payload)
    token = outbox[-1][1]
    await client.post("/v1/verify-email", json={"token": token})
    row = env.DB.connection.execute(
        "SELECT email_verified_at FROM users"
    ).fetchone()
    assert row["email_verified_at"] is not None


async def test_expired_token_race_does_not_verify_user_or_consume_other_tokens(
    client: httpx.AsyncClient,
    user_payload: dict[str, Any],
    env: Any,
) -> None:
    """Reject a token that expires between lookup and the atomic consume."""
    await client.post("/v1/register", json=user_payload)
    token_row = env.DB.connection.execute(
        "SELECT id, user_id FROM email_verification_tokens"
    ).fetchone()
    env.DB.connection.execute(
        "UPDATE email_verification_tokens SET expires_at = ? WHERE id = ?",
        ("2000-01-01T00:00:00Z", token_row["id"]),
    )

    consumed = await D1VerificationRepository(env.DB).consume(
        token_id=token_row["id"],
        user_id=token_row["user_id"],
        now="2026-12-19T00:00:00Z",
    )

    assert consumed is False
    user = env.DB.connection.execute(
        "SELECT email_verified_at FROM users WHERE id = ?",
        (token_row["user_id"],),
    ).fetchone()
    stored_token = env.DB.connection.execute(
        "SELECT used_at FROM email_verification_tokens WHERE id = ?",
        (token_row["id"],),
    ).fetchone()
    assert user["email_verified_at"] is None
    assert stored_token["used_at"] is None
