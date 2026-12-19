"""Access-token revocation via token_version and introspection tests."""

from __future__ import annotations

from typing import Any

import httpx
import jwt


async def _login_tokens(
    login_user: Any, user_payload: dict[str, Any]
) -> dict[str, Any]:
    login = await login_user(user_payload["email"], user_payload["password"])
    assert login.status_code == 200, login.text
    return login.json()


def _headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


async def test_login_token_carries_version_zero(
    user_payload: dict[str, Any], verified_user: Any, login_user: Any
) -> None:
    """Fresh tokens carry ver=0 and match the stored version."""
    await verified_user()
    tokens = await _login_tokens(login_user, user_payload)
    claims = jwt.decode(
        tokens["access_token"], options={"verify_signature": False}
    )
    assert claims["ver"] == 0


async def test_logout_all_revokes_existing_access_tokens(
    client: httpx.AsyncClient,
    env: Any,
    user_payload: dict[str, Any],
    verified_user: Any,
    login_user: Any,
) -> None:
    """After logout-all, issued access tokens fail immediately."""
    await verified_user()
    tokens = await _login_tokens(login_user, user_payload)
    headers = _headers(tokens["access_token"])
    assert (await client.get("/v1/me", headers=headers)).status_code == 200

    logged_out = await client.post("/v1/logout-all", headers=headers)
    assert logged_out.status_code == 204, logged_out.text

    row = env.DB.connection.execute(
        "SELECT token_version FROM users"
    ).fetchone()
    assert row["token_version"] == 1

    rejected = await client.get("/v1/me", headers=headers)
    assert rejected.status_code == 401
    assert rejected.json()["error"]["code"] == "invalid_token"

    # A fresh login works and carries the bumped version through refresh.
    fresh = await _login_tokens(login_user, user_payload)
    claims = jwt.decode(
        fresh["access_token"], options={"verify_signature": False}
    )
    assert claims["ver"] == 1
    refreshed = await client.post(
        "/v1/refresh", json={"refresh_token": fresh["refresh_token"]}
    )
    assert refreshed.status_code == 200, refreshed.text
    me = await client.get(
        "/v1/me", headers=_headers(refreshed.json()["access_token"])
    )
    assert me.status_code == 200, me.text


async def test_single_logout_keeps_other_tokens_valid(
    client: httpx.AsyncClient,
    user_payload: dict[str, Any],
    verified_user: Any,
    login_user: Any,
) -> None:
    """Single-session logout does not bump the version (documented scope)."""
    await verified_user()
    first = await _login_tokens(login_user, user_payload)
    second = await _login_tokens(login_user, user_payload)

    logged_out = await client.post(
        "/v1/logout", json={"refresh_token": first["refresh_token"]}
    )
    assert logged_out.status_code == 204, logged_out.text

    me = await client.get("/v1/me", headers=_headers(second["access_token"]))
    assert me.status_code == 200, me.text


async def test_deactivation_bumps_version_and_blocks(
    client: httpx.AsyncClient,
    env: Any,
    user_payload: dict[str, Any],
    verified_user: Any,
    login_user: Any,
) -> None:
    """Setting is_active=0 bumps token_version via trigger and blocks."""
    await verified_user()
    tokens = await _login_tokens(login_user, user_payload)
    env.DB.connection.execute("UPDATE users SET is_active = 0")

    row = env.DB.connection.execute(
        "SELECT token_version FROM users"
    ).fetchone()
    assert row["token_version"] == 1

    me = await client.get("/v1/me", headers=_headers(tokens["access_token"]))
    assert me.status_code == 403
    assert me.json()["error"]["code"] == "account_inactive"

    introspected = await client.post(
        "/v1/introspect", json={"token": tokens["access_token"]}
    )
    assert introspected.json()["active"] is False


async def test_deleted_user_token_is_inactive(
    client: httpx.AsyncClient,
    user_payload: dict[str, Any],
    verified_user: Any,
    login_user: Any,
) -> None:
    """Deletion removes the account; its tokens introspect inactive."""
    await verified_user()
    tokens = await _login_tokens(login_user, user_payload)
    headers = _headers(tokens["access_token"])
    assert (await client.delete("/v1/me", headers=headers)).status_code == 204

    introspected = await client.post(
        "/v1/introspect", json={"token": tokens["access_token"]}
    )
    assert introspected.status_code == 200
    assert introspected.json()["active"] is False


async def test_introspect_active_token(
    client: httpx.AsyncClient,
    user_payload: dict[str, Any],
    verified_user: Any,
    login_user: Any,
) -> None:
    """A current token introspects active with identity fields only."""
    user = await verified_user()
    tokens = await _login_tokens(login_user, user_payload)

    response = await client.post(
        "/v1/introspect", json={"token": tokens["access_token"]}
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["active"] is True
    assert body["sub"] == user["id"]
    assert body["username"] == "ada-lovelace"
    assert body["ver"] == 0
    assert body["exp"] > 0
    assert "email" not in body


async def test_introspect_rejects_garbage_and_tampered_tokens(
    client: httpx.AsyncClient,
    user_payload: dict[str, Any],
    verified_user: Any,
    login_user: Any,
) -> None:
    """Malformed or wrongly signed tokens introspect inactive, not 401."""
    await verified_user()
    tokens = await _login_tokens(login_user, user_payload)
    tampered = tokens["access_token"][:-2] + (
        "aa" if not tokens["access_token"].endswith("aa") else "bb"
    )
    for token in ("not-a-real-token-value", tampered):
        response = await client.post("/v1/introspect", json={"token": token})
        assert response.status_code == 200, response.text
        assert response.json()["active"] is False


async def test_introspect_after_logout_all_is_inactive(
    client: httpx.AsyncClient,
    user_payload: dict[str, Any],
    verified_user: Any,
    login_user: Any,
) -> None:
    """A version-revoked token introspects inactive for consumers."""
    await verified_user()
    tokens = await _login_tokens(login_user, user_payload)
    headers = _headers(tokens["access_token"])
    assert (
        await client.post("/v1/logout-all", headers=headers)
    ).status_code == 204

    response = await client.post(
        "/v1/introspect", json={"token": tokens["access_token"]}
    )
    assert response.json()["active"] is False


async def test_introspect_is_rate_limited(
    client: httpx.AsyncClient,
    env: Any,
    user_payload: dict[str, Any],
    verified_user: Any,
    login_user: Any,
) -> None:
    """Introspection is per-IP limited and returns 429 with Retry-After."""
    env.RATE_LIMIT_INTROSPECT_IP_MAX = "1"
    await verified_user()
    tokens = await _login_tokens(login_user, user_payload)
    headers = {"CF-Connecting-IP": "203.0.113.44"}
    first = await client.post(
        "/v1/introspect",
        headers=headers,
        json={"token": tokens["access_token"]},
    )
    assert first.status_code == 200, first.text
    second = await client.post(
        "/v1/introspect",
        headers=headers,
        json={"token": tokens["access_token"]},
    )
    assert second.status_code == 429
    assert second.headers["retry-after"]


async def test_profile_response_does_not_expose_token_version(
    client: httpx.AsyncClient,
    user_payload: dict[str, Any],
    verified_user: Any,
    login_user: Any,
) -> None:
    """token_version is internal: /me never carries the field."""
    await verified_user()
    tokens = await _login_tokens(login_user, user_payload)
    me = await client.get("/v1/me", headers=_headers(tokens["access_token"]))
    assert me.status_code == 200, me.text
    assert "token_version" not in me.json()
