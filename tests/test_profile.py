"""Self-service profile update and account deletion tests."""

from __future__ import annotations

from typing import Any

import httpx


async def _headers(
    login_user: Any, user_payload: dict[str, Any]
) -> dict[str, str]:
    login = await login_user(user_payload["email"], user_payload["password"])
    assert login.status_code == 200, login.text
    return {"Authorization": f"Bearer {login.json()['access_token']}"}


async def test_patch_me_updates_profile(
    client: httpx.AsyncClient,
    user_payload: dict[str, Any],
    verified_user: Any,
    login_user: Any,
) -> None:
    """A PATCH updates mutable profile fields and returns the profile."""
    await verified_user()
    headers = await _headers(login_user, user_payload)
    response = await client.patch(
        "/v1/auth/me",
        headers=headers,
        json={
            "first_name": "Ada Augusta",
            "last_name": "King",
            "phone": "+14155559999",
            "date_of_birth": "1991-02-03",
        },
    )
    assert response.status_code == 200, response.text
    profile = response.json()
    assert profile["first_name"] == "Ada Augusta"
    assert profile["last_name"] == "King"
    assert profile["phone"] == "+14155559999"
    assert profile["date_of_birth"] == "1991-02-03"
    assert profile["email"] == "ada@example.com"
    assert profile["is_admin"] is False


async def test_patch_me_normalizes_names_and_phone(
    client: httpx.AsyncClient,
    user_payload: dict[str, Any],
    verified_user: Any,
    login_user: Any,
) -> None:
    """PATCH applies the same normalization as registration."""
    await verified_user()
    headers = await _headers(login_user, user_payload)
    response = await client.patch(
        "/v1/auth/me",
        headers=headers,
        json={
            "first_name": "  Ada   Augusta ",
            "last_name": " King ",
            "phone": "+1 (415) 555-9999",
        },
    )
    assert response.status_code == 200, response.text
    profile = response.json()
    assert profile["first_name"] == "Ada Augusta"
    assert profile["last_name"] == "King"
    assert profile["phone"] == "+14155559999"


async def test_patch_me_only_updates_provided_fields(
    client: httpx.AsyncClient,
    user_payload: dict[str, Any],
    verified_user: Any,
    login_user: Any,
) -> None:
    """Fields omitted from a PATCH remain unchanged."""
    await verified_user()
    headers = await _headers(login_user, user_payload)
    response = await client.patch(
        "/v1/auth/me",
        headers=headers,
        json={"phone": "+14155550000"},
    )
    assert response.status_code == 200, response.text
    profile = response.json()
    assert profile["first_name"] == "Ada"
    assert profile["last_name"] == "Lovelace"
    assert profile["phone"] == "+14155550000"
    assert profile["date_of_birth"] == "1990-01-02"


async def test_patch_me_can_clear_date_of_birth(
    client: httpx.AsyncClient,
    user_payload: dict[str, Any],
    verified_user: Any,
    login_user: Any,
) -> None:
    """An explicit null clears the optional date of birth."""
    await verified_user()
    headers = await _headers(login_user, user_payload)
    response = await client.patch(
        "/v1/auth/me",
        headers=headers,
        json={"date_of_birth": None},
    )
    assert response.status_code == 200, response.text
    assert response.json()["date_of_birth"] is None


async def test_patch_me_rejects_empty_body(
    client: httpx.AsyncClient,
    user_payload: dict[str, Any],
    verified_user: Any,
    login_user: Any,
) -> None:
    """At least one profile field must be provided."""
    await verified_user()
    headers = await _headers(login_user, user_payload)
    response = await client.patch("/v1/auth/me", headers=headers, json={})
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_error"


async def test_patch_me_rejects_null_required_fields(
    client: httpx.AsyncClient,
    user_payload: dict[str, Any],
    verified_user: Any,
    login_user: Any,
) -> None:
    """Required profile fields cannot be set to null."""
    await verified_user()
    headers = await _headers(login_user, user_payload)
    response = await client.patch(
        "/v1/auth/me",
        headers=headers,
        json={"first_name": None},
    )
    assert response.status_code == 422


async def test_patch_me_rejects_unknown_fields(
    client: httpx.AsyncClient,
    user_payload: dict[str, Any],
    verified_user: Any,
    login_user: Any,
) -> None:
    """Clients cannot update identity, status, or admin fields."""
    await verified_user()
    headers = await _headers(login_user, user_payload)
    for field, value in (
        ("email", "new@example.com"),
        ("is_admin", True),
        ("is_active", False),
        ("password", "New-Passw0rd!2026"),
    ):
        response = await client.patch(
            "/v1/auth/me", headers=headers, json={field: value}
        )
        assert response.status_code == 422, field


async def test_patch_me_rejects_invalid_phone(
    client: httpx.AsyncClient,
    user_payload: dict[str, Any],
    verified_user: Any,
    login_user: Any,
) -> None:
    """PATCH validates phone numbers like registration."""
    await verified_user()
    headers = await _headers(login_user, user_payload)
    response = await client.patch(
        "/v1/auth/me", headers=headers, json={"phone": "not-a-phone"}
    )
    assert response.status_code == 422


async def test_patch_me_rejects_future_date_of_birth(
    client: httpx.AsyncClient,
    user_payload: dict[str, Any],
    verified_user: Any,
    login_user: Any,
) -> None:
    """PATCH rejects implausible dates of birth."""
    await verified_user()
    headers = await _headers(login_user, user_payload)
    response = await client.patch(
        "/v1/auth/me",
        headers=headers,
        json={"date_of_birth": "2999-01-01"},
    )
    assert response.status_code == 422


async def test_patch_me_requires_authentication(
    client: httpx.AsyncClient,
) -> None:
    """Profile updates require a bearer token."""
    response = await client.patch("/v1/auth/me", json={"first_name": "Ada"})
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "missing_token"


async def test_patch_me_rejects_inactive_user(
    client: httpx.AsyncClient,
    user_payload: dict[str, Any],
    verified_user: Any,
    login_user: Any,
    env: Any,
) -> None:
    """Deactivated users cannot update their profile."""
    await verified_user()
    headers = await _headers(login_user, user_payload)
    env.DB.connection.execute("UPDATE users SET is_active = 0")
    response = await client.patch(
        "/v1/auth/me", headers=headers, json={"first_name": "Ada"}
    )
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "account_inactive"


async def test_delete_me_removes_user_and_sessions(
    client: httpx.AsyncClient,
    user_payload: dict[str, Any],
    verified_user: Any,
    login_user: Any,
    env: Any,
) -> None:
    """Deleting an account removes the user, sessions, and tokens."""
    await verified_user()
    login = await login_user(user_payload["email"], user_payload["password"])
    assert login.status_code == 200, login.text
    tokens = login.json()
    headers = {"Authorization": f"Bearer {tokens['access_token']}"}
    response = await client.delete("/v1/auth/me", headers=headers)
    assert response.status_code == 204
    for table in ("users", "sessions", "email_verification_tokens"):
        row = env.DB.connection.execute(
            f"SELECT COUNT(*) AS count FROM {table}"  # noqa: S608
        ).fetchone()
        assert row["count"] == 0, table
    me = await client.get("/v1/auth/me", headers=headers)
    assert me.status_code == 401
    refreshed = await client.post(
        "/v1/auth/refresh",
        json={"refresh_token": tokens["refresh_token"]},
    )
    assert refreshed.status_code == 401


async def test_delete_me_protects_admin(
    client: httpx.AsyncClient,
    user_payload: dict[str, Any],
    verified_user: Any,
    login_user: Any,
    env: Any,
) -> None:
    """Permanent admins cannot delete their own account."""
    await verified_user()
    headers = await _headers(login_user, user_payload)
    env.DB.connection.execute("UPDATE users SET is_admin = 1")
    response = await client.delete("/v1/auth/me", headers=headers)
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "admin_protected"
    row = env.DB.connection.execute(
        "SELECT COUNT(*) AS count FROM users"
    ).fetchone()
    assert row["count"] == 1


async def test_delete_me_requires_authentication(
    client: httpx.AsyncClient,
) -> None:
    """Account deletion requires a bearer token."""
    response = await client.delete("/v1/auth/me")
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "missing_token"


async def test_delete_me_rejects_inactive_user(
    client: httpx.AsyncClient,
    user_payload: dict[str, Any],
    verified_user: Any,
    login_user: Any,
    env: Any,
) -> None:
    """Deactivated users cannot delete their account."""
    await verified_user()
    headers = await _headers(login_user, user_payload)
    env.DB.connection.execute("UPDATE users SET is_active = 0")
    response = await client.delete("/v1/auth/me", headers=headers)
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "account_inactive"
