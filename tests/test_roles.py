"""Administrator role assignment and access-token claim behavior."""

from __future__ import annotations

from typing import Any

import httpx
import jwt
import pytest

ROLE_NAMES = ["agent", "channels:editor"]
PASSWORD = "Str0ng-Passw0rd!2026"


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


async def test_role_change_updates_profile_claims_and_revokes_old_access_token(
    client: httpx.AsyncClient,
    env: Any,
    user_payload: dict[str, Any],
    verified_user: Any,
    register: Any,
    outbox: list[tuple[str, str]],
    login_user: Any,
) -> None:
    """Changing roles appears in new tokens and invalidates old access JWTs."""
    admin = await verified_user()
    env.DB.connection.execute(
        "UPDATE users SET is_admin = 1 WHERE id = ?", (admin["id"],)
    )
    admin_login = await login_user(
        user_payload["email"], user_payload["password"]
    )
    admin_token = admin_login.json()["access_token"]

    target_response = await register(
        first_name="Grace",
        last_name="Hopper",
        email="grace@example.com",
        phone="+14155552672",
    )
    assert target_response.status_code == 201, target_response.text
    verified = await client.post(
        "/v1/verify-email", json={"token": outbox[-1][1]}
    )
    assert verified.status_code == 200, verified.text

    target_login = await login_user("grace@example.com", PASSWORD)
    assert target_login.status_code == 200, target_login.text
    old_access_token = target_login.json()["access_token"]
    old_refresh_token = target_login.json()["refresh_token"]
    old_claims = jwt.decode(
        old_access_token, options={"verify_signature": False}
    )
    assert old_claims["roles"] == []
    assert old_claims["ver"] == 0

    assigned = await client.put(
        f"/v1/users/{target_response.json()['user']['id']}/roles",
        headers=_auth(admin_token),
        json={"roles": ROLE_NAMES},
    )
    assert assigned.status_code == 200, assigned.text
    assert assigned.json()["roles"] == ROLE_NAMES

    row = env.DB.connection.execute(
        "SELECT roles, token_version FROM users WHERE id = ?",
        (target_response.json()["user"]["id"],),
    ).fetchone()
    assert row["roles"] == '["agent","channels:editor"]'
    assert row["token_version"] == 1

    stale = await client.get("/v1/me", headers=_auth(old_access_token))
    assert stale.status_code == 401
    assert stale.json()["error"]["code"] == "invalid_token"
    introspection = await client.post(
        "/v1/introspect", json={"token": old_access_token}
    )
    assert introspection.status_code == 200
    assert introspection.json()["active"] is False

    refreshed = await client.post(
        "/v1/refresh", json={"refresh_token": old_refresh_token}
    )
    assert refreshed.status_code == 200, refreshed.text
    refreshed_claims = jwt.decode(
        refreshed.json()["access_token"], options={"verify_signature": False}
    )
    assert refreshed_claims["roles"] == ROLE_NAMES
    assert refreshed_claims["ver"] == 1

    updated_login = await login_user("grace@example.com", PASSWORD)
    updated_claims = jwt.decode(
        updated_login.json()["access_token"],
        options={"verify_signature": False},
    )
    assert updated_claims["roles"] == ROLE_NAMES


async def test_roles_can_only_be_assigned_by_an_admin(
    client: httpx.AsyncClient,
    user_payload: dict[str, Any],
    verified_user: Any,
    login_user: Any,
) -> None:
    """A regular user cannot assign roles, even to their own account."""
    user = await verified_user()
    login = await login_user(user_payload["email"], user_payload["password"])
    response = await client.put(
        f"/v1/users/{user['id']}/roles",
        headers=_auth(login.json()["access_token"]),
        json={"roles": ["admin"]},
    )
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "admin_required"


@pytest.mark.parametrize(
    "roles",
    [
        ["not a role"],
        ["agent", "AGENT"],
        ["a" * 65],
        ["agent"] * 51,
    ],
)
async def test_role_assignment_validates_role_names(
    client: httpx.AsyncClient,
    env: Any,
    user_payload: dict[str, Any],
    verified_user: Any,
    login_user: Any,
    roles: list[str],
) -> None:
    """Role lists use bounded, unique identifiers."""
    admin = await verified_user()
    env.DB.connection.execute(
        "UPDATE users SET is_admin = 1 WHERE id = ?", (admin["id"],)
    )
    login = await login_user(user_payload["email"], user_payload["password"])
    response = await client.put(
        f"/v1/users/{admin['id']}/roles",
        headers=_auth(login.json()["access_token"]),
        json={"roles": roles},
    )
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_error"
