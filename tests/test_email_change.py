"""Authenticated email-address change and re-verification tests."""

from __future__ import annotations

from datetime import timedelta
from typing import Any

import httpx
import pytest

from auth_thavarshan_com.core.time import to_iso, utc_now
from auth_thavarshan_com.services import email_delivery

TEST_PASSWORD = "Str0ng-Passw0rd!2026"
REAL_SEND_EMAIL_CHANGE = email_delivery.send_email_change_verification_email
REAL_SEND_EMAIL_CHANGE_NOTICE = email_delivery.send_email_change_notice


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


async def _request_change(
    client: httpx.AsyncClient,
    token: str,
    new_email: str,
    password: str = TEST_PASSWORD,
) -> httpx.Response:
    return await client.post(
        "/v1/me/email",
        headers=_auth(token),
        json={"new_email": new_email, "password": password},
    )


async def test_email_change_waits_for_new_address_verification(
    client: httpx.AsyncClient,
    env: Any,
    user_payload: dict[str, Any],
    verified_user: Any,
    login_user: Any,
    outbox: list[tuple[str, str]],
    email_notices: list[tuple[str, str]],
) -> None:
    """The old address stays active until the new-address token is consumed."""
    user = await verified_user()
    env.DB.connection.execute(
        "UPDATE users SET email_verified_at = ? WHERE id = ?",
        ("2020-01-01T00:00:00Z", user["id"]),
    )
    login = await login_user(user_payload["email"], user_payload["password"])
    tokens = login.json()

    requested = await _request_change(
        client, tokens["access_token"], "New.Address@example.com"
    )
    assert requested.status_code == 202, requested.text
    assert requested.json()["email_verification_sent"] is True
    assert email_notices == [("ada@example.com", "new.address@example.com")]

    # The email and verified state remain untouched before confirmation.
    before = await client.get("/v1/me", headers=_auth(tokens["access_token"]))
    assert before.status_code == 200
    assert before.json()["email"] == "ada@example.com"
    assert before.json()["email_verified_at"] == "2020-01-01T00:00:00Z"
    assert (
        env.DB.connection.execute(
            "SELECT email FROM users WHERE id = ?", (user["id"],)
        ).fetchone()["email"]
        == "ada@example.com"
    )

    token_recipient, raw_token = outbox[-1]
    assert token_recipient == "new.address@example.com"
    stored = env.DB.connection.execute(
        "SELECT token_hash, new_email FROM email_change_requests "
        "WHERE user_id = ?",
        (user["id"],),
    ).fetchone()
    assert stored["new_email"] == "new.address@example.com"
    assert stored["token_hash"] != raw_token
    assert len(stored["token_hash"]) == 64

    confirmed = await client.post(
        "/v1/me/email/confirm", json={"token": raw_token}
    )
    assert confirmed.status_code == 200, confirmed.text
    assert confirmed.json()["message"] == "Email address updated"

    after = await client.get("/v1/me", headers=_auth(tokens["access_token"]))
    assert after.status_code == 200, after.text
    assert after.json()["email"] == "new.address@example.com"
    assert after.json()["email_verified_at"]

    assert (
        await login_user("ada@example.com", user_payload["password"])
    ).status_code == 401
    assert (
        await login_user("new.address@example.com", user_payload["password"])
    ).status_code == 200

    reused = await client.post(
        "/v1/me/email/confirm", json={"token": raw_token}
    )
    assert reused.status_code == 400
    assert reused.json()["error"]["code"] == "invalid_email_change_token"


async def test_email_change_delivery_formats_link_and_escapes_notice(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Delivery uses the configured confirmation URL and safe HTML copy."""
    from types import SimpleNamespace

    sent: list[dict[str, Any]] = []

    async def capture(_api_key: str, payload: dict[str, Any]) -> None:
        sent.append(payload)

    monkeypatch.setattr(email_delivery, "_post_resend", capture)
    env = SimpleNamespace(
        RESEND_API_KEY="re_test",
        EMAIL_FROM="auth@example.com",
        EMAIL_CHANGE_VERIFICATION_URL="https://app.example.com/change",
    )

    await REAL_SEND_EMAIL_CHANGE(
        env, to_email="new@example.com", token="opaque/token"
    )
    assert (
        "https://app.example.com/change?token=opaque%2Ftoken" in sent[0]["text"]
    )
    assert sent[0]["to"] == ["new@example.com"]

    await REAL_SEND_EMAIL_CHANGE_NOTICE(
        env,
        to_email="old@example.com",
        new_email="new&<script>@example.com",
    )
    assert sent[1]["to"] == ["old@example.com"]
    assert "new&amp;&lt;script&gt;@example.com" in sent[1]["html"]
    assert "<script>" not in sent[1]["html"]


async def test_email_change_requires_current_password(
    client: httpx.AsyncClient,
    user_payload: dict[str, Any],
    verified_user: Any,
    login_user: Any,
    env: Any,
) -> None:
    """A wrong password cannot create a pending address transition."""
    await verified_user()
    login = await login_user(user_payload["email"], user_payload["password"])
    tokens = login.json()
    response = await _request_change(
        client,
        tokens["access_token"],
        "new@example.com",
        password="Incorrect-password-123!",
    )
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "invalid_credentials"
    assert (
        env.DB.connection.execute(
            "SELECT COUNT(*) FROM email_change_requests"
        ).fetchone()[0]
        == 0
    )
    profile = await client.get("/v1/me", headers=_auth(tokens["access_token"]))
    assert profile.json()["email"] == user_payload["email"]


async def test_new_request_invalidates_previous_confirmation_token(
    client: httpx.AsyncClient,
    user_payload: dict[str, Any],
    verified_user: Any,
    login_user: Any,
    outbox: list[tuple[str, str]],
) -> None:
    """Replacing a pending request makes its earlier token unusable."""
    await verified_user()
    login = await login_user(user_payload["email"], user_payload["password"])
    access_token = login.json()["access_token"]

    first = await _request_change(client, access_token, "first-new@example.com")
    assert first.status_code == 202, first.text
    old_token = outbox[-1][1]
    second = await _request_change(
        client, access_token, "second-new@example.com"
    )
    assert second.status_code == 202, second.text
    new_token = outbox[-1][1]

    stale = await client.post("/v1/me/email/confirm", json={"token": old_token})
    assert stale.status_code == 400
    confirmed = await client.post(
        "/v1/me/email/confirm", json={"token": new_token}
    )
    assert confirmed.status_code == 200, confirmed.text


async def test_email_change_rejects_current_or_used_email(
    client: httpx.AsyncClient,
    user_payload: dict[str, Any],
    verified_user: Any,
    login_user: Any,
    register: Any,
) -> None:
    """Request-time uniqueness checks reject current and other account email."""
    await verified_user()
    second = await register(
        first_name="Grace",
        last_name="Hopper",
        email="grace@example.com",
    )
    assert second.status_code == 201, second.text
    tokens = (
        await login_user(user_payload["email"], user_payload["password"])
    ).json()

    unchanged = await _request_change(
        client, tokens["access_token"], "ADA@example.com"
    )
    assert unchanged.status_code == 409
    assert unchanged.json()["error"]["code"] == "email_unchanged"

    duplicate = await _request_change(
        client, tokens["access_token"], "GRACE@example.com"
    )
    assert duplicate.status_code == 409
    assert duplicate.json()["error"]["code"] == "email_in_use"


async def test_expired_email_change_token_does_not_change_email(
    client: httpx.AsyncClient,
    env: Any,
    user_payload: dict[str, Any],
    verified_user: Any,
    login_user: Any,
    outbox: list[tuple[str, str]],
) -> None:
    """Expired tokens cannot alter the active address."""
    user = await verified_user()
    tokens = (
        await login_user(user_payload["email"], user_payload["password"])
    ).json()
    requested = await _request_change(
        client, tokens["access_token"], "new@example.com"
    )
    assert requested.status_code == 202
    raw_token = outbox[-1][1]
    expired = to_iso(utc_now() - timedelta(days=1))
    env.DB.connection.execute(
        "UPDATE email_change_requests SET expires_at = ? WHERE user_id = ?",
        (expired, user["id"]),
    )

    response = await client.post(
        "/v1/me/email/confirm", json={"token": raw_token}
    )
    assert response.status_code == 400
    profile = await client.get("/v1/me", headers=_auth(tokens["access_token"]))
    assert profile.json()["email"] == "ada@example.com"


async def test_email_claimed_after_request_conflicts_and_consumes_token(
    client: httpx.AsyncClient,
    env: Any,
    user_payload: dict[str, Any],
    verified_user: Any,
    login_user: Any,
    register: Any,
    outbox: list[tuple[str, str]],
) -> None:
    """Confirmation rechecks uniqueness and consumes a conflicting token."""
    user = await verified_user()
    tokens = (
        await login_user(user_payload["email"], user_payload["password"])
    ).json()
    requested = await _request_change(
        client, tokens["access_token"], "claimed-later@example.com"
    )
    assert requested.status_code == 202
    raw_token = outbox[-1][1]

    second = await register(
        first_name="Grace",
        last_name="Hopper",
        email="claimed-later@example.com",
    )
    assert second.status_code == 201, second.text

    conflict = await client.post(
        "/v1/me/email/confirm", json={"token": raw_token}
    )
    assert conflict.status_code == 409
    assert conflict.json()["error"]["code"] == "email_in_use"

    reused = await client.post(
        "/v1/me/email/confirm", json={"token": raw_token}
    )
    assert reused.status_code == 400
    assert (
        env.DB.connection.execute(
            "SELECT email FROM users WHERE id = ?", (user["id"],)
        ).fetchone()["email"]
        == "ada@example.com"
    )


async def test_email_change_password_failures_are_rate_limited(
    client: httpx.AsyncClient,
    env: Any,
    user_payload: dict[str, Any],
    verified_user: Any,
    login_user: Any,
) -> None:
    """Repeated wrong passwords on email change count toward lockout."""
    env.RATE_LIMIT_LOGIN_LOCKOUT_THRESHOLD = "2"
    env.RATE_LIMIT_LOGIN_IP_MAX = "100"
    env.RATE_LIMIT_LOGIN_EMAIL_MAX = "100"
    await verified_user()
    tokens = (
        await login_user(user_payload["email"], user_payload["password"])
    ).json()

    first = await _request_change(
        client, tokens["access_token"], "new1@example.com", password="wrong1"
    )
    assert first.status_code == 401

    second = await _request_change(
        client, tokens["access_token"], "new2@example.com", password="wrong2"
    )
    assert second.status_code == 401

    blocked = await _request_change(
        client, tokens["access_token"], "new3@example.com", password="wrong3"
    )
    assert blocked.status_code == 429
    assert blocked.json()["error"]["code"] == "rate_limited"
    assert "retry-after" in blocked.headers
