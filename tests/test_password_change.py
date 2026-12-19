"""Authenticated password change behavior and session invalidation."""

from __future__ import annotations

from typing import Any

import httpx
import pytest

from auth_thavarshan_com.services import email_delivery

NEW_PASSWORD = "N3w-C0rrect-Horse!2026"


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


async def test_password_change_updates_credentials_and_revokes_all_tokens(
    client: httpx.AsyncClient,
    env: Any,
    user_payload: dict[str, Any],
    verified_user: Any,
    login_user: Any,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A password change revokes every refresh and access token."""
    user = await verified_user()
    first = (
        await login_user(user_payload["email"], user_payload["password"])
    ).json()
    second = (
        await login_user(user_payload["email"], user_payload["password"])
    ).json()
    notices: list[tuple[str, str]] = []

    async def capture_notice(
        _env: Any,
        *,
        to_email: str,
        kind: str,
        changed_fields: tuple[str, ...] = (),
    ) -> bool:
        notices.append((to_email, kind))
        return True

    monkeypatch.setattr(email_delivery, "send_account_email", capture_notice)
    response = await client.post(
        "/v1/me/password",
        headers=_auth(first["access_token"]),
        json={
            "current_password": user_payload["password"],
            "new_password": NEW_PASSWORD,
        },
    )
    assert response.status_code == 204, response.text
    assert response.content == b""
    assert notices == [(user_payload["email"], "password_changed")]

    row = env.DB.connection.execute(
        "SELECT token_version FROM users WHERE id = ?", (user["id"],)
    ).fetchone()
    assert row["token_version"] == 1
    active_sessions = env.DB.connection.execute(
        "SELECT COUNT(*) FROM sessions "
        "WHERE user_id = ? AND revoked_at IS NULL",
        (user["id"],),
    ).fetchone()[0]
    assert active_sessions == 0

    for access_token in (first["access_token"], second["access_token"]):
        rejected = await client.get("/v1/me", headers=_auth(access_token))
        assert rejected.status_code == 401
        assert rejected.json()["error"]["code"] == "invalid_token"

    refresh = await client.post(
        "/v1/refresh", json={"refresh_token": second["refresh_token"]}
    )
    assert refresh.status_code == 401
    assert refresh.json()["error"]["code"] == "invalid_refresh_token"

    old_password = await login_user(
        user_payload["email"], user_payload["password"]
    )
    assert old_password.status_code == 401
    new_password = await login_user(user_payload["email"], NEW_PASSWORD)
    assert new_password.status_code == 200, new_password.text


async def test_wrong_current_password_is_generic_and_rate_limited(
    client: httpx.AsyncClient,
    env: Any,
    user_payload: dict[str, Any],
    verified_user: Any,
    login_user: Any,
) -> None:
    """Wrong credentials return a generic error and count toward lockout."""
    await verified_user()
    tokens = (
        await login_user(user_payload["email"], user_payload["password"])
    ).json()
    user_id = env.DB.connection.execute(
        "SELECT id FROM users WHERE email = ?", (user_payload["email"],)
    ).fetchone()["id"]
    original_hash = env.DB.connection.execute(
        "SELECT password_hash FROM users WHERE id = ?", (user_id,)
    ).fetchone()["password_hash"]
    env.RATE_LIMIT_LOGIN_IP_MAX = "1"
    headers = {
        **_auth(tokens["access_token"]),
        "CF-Connecting-IP": "203.0.113.24",
    }
    payload = {
        "current_password": "Wrong-Current-Password!2026",
        "new_password": NEW_PASSWORD,
    }

    rejected = await client.post(
        "/v1/me/password", headers=headers, json=payload
    )
    assert rejected.status_code == 401
    assert rejected.json()["error"] == {
        "code": "invalid_credentials",
        "message": "Invalid email or password",
    }

    limited = await client.post(
        "/v1/me/password", headers=headers, json=payload
    )
    assert limited.status_code == 429
    assert limited.headers["retry-after"]
    current_hash = env.DB.connection.execute(
        "SELECT password_hash FROM users WHERE id = ?", (user_id,)
    ).fetchone()["password_hash"]
    assert current_hash == original_hash


async def test_password_change_enforces_registration_strength_policy(
    client: httpx.AsyncClient,
    user_payload: dict[str, Any],
    verified_user: Any,
    login_user: Any,
) -> None:
    """A weak new password is rejected before changing credentials."""
    await verified_user()
    tokens = (
        await login_user(user_payload["email"], user_payload["password"])
    ).json()
    response = await client.post(
        "/v1/me/password",
        headers=_auth(tokens["access_token"]),
        json={
            "current_password": user_payload["password"],
            "new_password": "weak",
        },
    )
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_error"
    assert (
        await login_user(user_payload["email"], user_payload["password"])
    ).status_code == 200
