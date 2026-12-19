"""Login and authenticated profile tests."""

from __future__ import annotations

from typing import Any

import httpx
import jwt

USER_FIELDS = {
    "id",
    "first_name",
    "last_name",
    "username",
    "email",
    "phone",
    "date_of_birth",
    "is_active",
    "is_admin",
    "roles",
    "email_verified_at",
    "phone_verified_at",
    "last_login_at",
    "created_at",
    "updated_at",
}


async def test_login_issues_tokens(
    client: httpx.AsyncClient,
    user_payload: dict[str, Any],
    verified_user: Any,
    login_user: Any,
) -> None:
    """A verified user receives an access and refresh token."""
    await verified_user()
    response = await login_user(user_payload["email"], user_payload["password"])
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["token_type"] == "Bearer"
    assert body["expires_in"] == 900
    assert body["access_token"]
    assert body["refresh_token"]
    claims = jwt.decode(
        body["access_token"], options={"verify_signature": False}
    )
    assert set(claims) == {
        "sub",
        "iss",
        "aud",
        "iat",
        "exp",
        "jti",
        "ver",
        "roles",
    }
    assert claims["roles"] == []


async def test_login_rejects_wrong_password(
    client: httpx.AsyncClient,
    user_payload: dict[str, Any],
    verified_user: Any,
    login_user: Any,
) -> None:
    """Wrong passwords receive a generic credential error."""
    await verified_user()
    response = await login_user(user_payload["email"], "Wrong-Passw0rd!23")
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "invalid_credentials"


async def test_login_rejects_unknown_email_generically(
    client: httpx.AsyncClient,
    user_payload: dict[str, Any],
    verified_user: Any,
    login_user: Any,
) -> None:
    """Unknown emails are indistinguishable from wrong passwords."""
    await verified_user()
    known = await login_user(user_payload["email"], "Wrong-Passw0rd!23")
    unknown = await login_user("nobody@example.com", "Wrong-Passw0rd!23")
    assert known.status_code == unknown.status_code == 401
    assert known.json() == unknown.json()


async def test_login_rejects_unverified_email(
    client: httpx.AsyncClient,
    user_payload: dict[str, Any],
    register: Any,
    login_user: Any,
) -> None:
    """Unverified accounts cannot log in."""
    await register()
    response = await login_user(user_payload["email"], user_payload["password"])
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "email_not_verified"


async def test_login_rejects_inactive_account(
    client: httpx.AsyncClient,
    user_payload: dict[str, Any],
    verified_user: Any,
    login_user: Any,
    env: Any,
) -> None:
    """Deactivated accounts cannot log in."""
    await verified_user()
    env.DB.connection.execute("UPDATE users SET is_active = 0")
    response = await login_user(user_payload["email"], user_payload["password"])
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "account_inactive"


async def test_login_updates_last_login_at(
    client: httpx.AsyncClient,
    user_payload: dict[str, Any],
    verified_user: Any,
    login_user: Any,
    env: Any,
) -> None:
    """last_login_at is written only after successful authentication."""
    await verified_user()
    before = env.DB.connection.execute(
        "SELECT last_login_at FROM users"
    ).fetchone()
    assert before["last_login_at"] is None
    await login_user(user_payload["email"], user_payload["password"])
    after = env.DB.connection.execute(
        "SELECT last_login_at FROM users"
    ).fetchone()
    assert after["last_login_at"] is not None


async def test_me_returns_public_profile(
    client: httpx.AsyncClient,
    user_payload: dict[str, Any],
    verified_user: Any,
    login_user: Any,
) -> None:
    """The /me endpoint returns only public profile fields."""
    await verified_user()
    login = await login_user(user_payload["email"], user_payload["password"])
    access_token = login.json()["access_token"]
    response = await client.get(
        "/v1/me",
        headers={"Authorization": f"Bearer {access_token}"},
    )
    assert response.status_code == 200, response.text
    profile = response.json()
    assert set(profile) == USER_FIELDS
    assert profile["email"] == "ada@example.com"
    assert profile["phone"] == "+14155552671"
    assert "password_hash" not in profile
    assert "password" not in profile


async def test_me_requires_authentication(
    client: httpx.AsyncClient,
) -> None:
    """Missing bearer tokens are rejected."""
    response = await client.get("/v1/me")
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "missing_token"


async def test_me_rejects_invalid_token(
    client: httpx.AsyncClient,
) -> None:
    """Malformed bearer tokens are rejected."""
    response = await client.get(
        "/v1/me",
        headers={"Authorization": "Bearer not-a-jwt"},
    )
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "invalid_token"
