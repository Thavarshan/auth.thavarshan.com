"""Refresh-token rotation, reuse detection, and logout tests."""

from __future__ import annotations

import asyncio
from typing import Any

import httpx


async def _tokens(
    login_user: Any, user_payload: dict[str, Any]
) -> dict[str, str]:
    response = await login_user(user_payload["email"], user_payload["password"])
    assert response.status_code == 200, response.text
    return response.json()


async def test_refresh_rotates_tokens(
    client: httpx.AsyncClient,
    user_payload: dict[str, Any],
    verified_user: Any,
    login_user: Any,
) -> None:
    """A refresh rotates the token and returns a usable access token."""
    await verified_user()
    issued = await _tokens(login_user, user_payload)
    response = await client.post(
        "/v1/auth/refresh",
        json={"refresh_token": issued["refresh_token"]},
    )
    assert response.status_code == 200, response.text
    rotated = response.json()
    assert rotated["refresh_token"] != issued["refresh_token"]
    assert rotated["access_token"] != issued["access_token"]
    me = await client.get(
        "/v1/auth/me",
        headers={"Authorization": f"Bearer {rotated['access_token']}"},
    )
    assert me.status_code == 200


async def test_reused_refresh_token_revokes_family(
    client: httpx.AsyncClient,
    user_payload: dict[str, Any],
    verified_user: Any,
    login_user: Any,
) -> None:
    """Presenting a rotated token revokes the whole session family."""
    await verified_user()
    issued = await _tokens(login_user, user_payload)
    first = await client.post(
        "/v1/auth/refresh",
        json={"refresh_token": issued["refresh_token"]},
    )
    assert first.status_code == 200
    replacement = first.json()["refresh_token"]
    reuse = await client.post(
        "/v1/auth/refresh",
        json={"refresh_token": issued["refresh_token"]},
    )
    assert reuse.status_code == 401
    assert reuse.json()["error"]["code"] == "invalid_refresh_token"
    after = await client.post(
        "/v1/auth/refresh",
        json={"refresh_token": replacement},
    )
    assert after.status_code == 401


async def test_concurrent_refresh_only_succeeds_once(
    client: httpx.AsyncClient,
    user_payload: dict[str, Any],
    verified_user: Any,
    login_user: Any,
) -> None:
    """Concurrent refreshes never create two valid replacement sessions."""
    await verified_user()
    issued = await _tokens(login_user, user_payload)
    payload = {"refresh_token": issued["refresh_token"]}
    responses = await asyncio.gather(
        client.post("/v1/auth/refresh", json=payload),
        client.post("/v1/auth/refresh", json=payload),
    )
    statuses = sorted(response.status_code for response in responses)
    assert statuses == [200, 401]
    winner = next(
        response for response in responses if response.status_code == 200
    )
    follow_up = await client.post(
        "/v1/auth/refresh",
        json={"refresh_token": winner.json()["refresh_token"]},
    )
    assert follow_up.status_code == 401


async def test_refresh_rejects_expired_session(
    client: httpx.AsyncClient,
    user_payload: dict[str, Any],
    verified_user: Any,
    login_user: Any,
    env: Any,
) -> None:
    """Expired refresh sessions are rejected."""
    await verified_user()
    issued = await _tokens(login_user, user_payload)
    env.DB.connection.execute(
        "UPDATE sessions SET expires_at = ?", ("2000-01-01T00:00:00Z",)
    )
    response = await client.post(
        "/v1/auth/refresh",
        json={"refresh_token": issued["refresh_token"]},
    )
    assert response.status_code == 401


async def test_refresh_rejects_inactive_user(
    client: httpx.AsyncClient,
    user_payload: dict[str, Any],
    verified_user: Any,
    login_user: Any,
    env: Any,
) -> None:
    """Deactivated users cannot rotate refresh tokens."""
    await verified_user()
    issued = await _tokens(login_user, user_payload)
    env.DB.connection.execute("UPDATE users SET is_active = 0")
    response = await client.post(
        "/v1/auth/refresh",
        json={"refresh_token": issued["refresh_token"]},
    )
    assert response.status_code == 401


async def test_refresh_rejects_unknown_token(
    client: httpx.AsyncClient,
) -> None:
    """Unknown refresh tokens are rejected."""
    response = await client.post(
        "/v1/auth/refresh", json={"refresh_token": "x" * 32}
    )
    assert response.status_code == 401


async def test_refresh_token_is_stored_hashed(
    client: httpx.AsyncClient,
    user_payload: dict[str, Any],
    verified_user: Any,
    login_user: Any,
    env: Any,
) -> None:
    """Only a SHA-256 hash of the refresh token is stored."""
    from auth_thavarshan_com.security.tokens import hash_token

    await verified_user()
    issued = await _tokens(login_user, user_payload)
    row = env.DB.connection.execute(
        "SELECT token_hash FROM sessions"
    ).fetchone()
    assert row["token_hash"] == hash_token(issued["refresh_token"])
    assert row["token_hash"] != issued["refresh_token"]


async def test_logout_revokes_current_session(
    client: httpx.AsyncClient,
    user_payload: dict[str, Any],
    verified_user: Any,
    login_user: Any,
) -> None:
    """Logout revokes the refresh session and is idempotent."""
    await verified_user()
    issued = await _tokens(login_user, user_payload)
    response = await client.post(
        "/v1/auth/logout",
        json={"refresh_token": issued["refresh_token"]},
    )
    assert response.status_code == 204
    refreshed = await client.post(
        "/v1/auth/refresh",
        json={"refresh_token": issued["refresh_token"]},
    )
    assert refreshed.status_code == 401
    again = await client.post(
        "/v1/auth/logout",
        json={"refresh_token": issued["refresh_token"]},
    )
    assert again.status_code == 204


async def test_logout_does_not_revoke_other_sessions(
    client: httpx.AsyncClient,
    user_payload: dict[str, Any],
    verified_user: Any,
    login_user: Any,
) -> None:
    """Logout affects only the session identified by the token."""
    await verified_user()
    first = await _tokens(login_user, user_payload)
    second = await _tokens(login_user, user_payload)
    await client.post(
        "/v1/auth/logout",
        json={"refresh_token": first["refresh_token"]},
    )
    refreshed = await client.post(
        "/v1/auth/refresh",
        json={"refresh_token": second["refresh_token"]},
    )
    assert refreshed.status_code == 200


async def test_logout_all_revokes_every_session(
    client: httpx.AsyncClient,
    user_payload: dict[str, Any],
    verified_user: Any,
    login_user: Any,
) -> None:
    """Logout-all revokes all active sessions for the user."""
    await verified_user()
    first = await _tokens(login_user, user_payload)
    second = await _tokens(login_user, user_payload)
    response = await client.post(
        "/v1/auth/logout-all",
        headers={"Authorization": f"Bearer {first['access_token']}"},
    )
    assert response.status_code == 204
    for issued in (first, second):
        refreshed = await client.post(
            "/v1/auth/refresh",
            json={"refresh_token": issued["refresh_token"]},
        )
        assert refreshed.status_code == 401


async def test_logout_all_requires_authentication(
    client: httpx.AsyncClient,
) -> None:
    """Logout-all requires a valid bearer token."""
    response = await client.post("/v1/auth/logout-all")
    assert response.status_code == 401
