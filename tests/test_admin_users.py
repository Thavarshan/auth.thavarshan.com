"""Administrator user-management API behavior."""

from __future__ import annotations

from typing import Any

import httpx

PASSWORD = "Str0ng-Passw0rd!2026"


async def _admin_headers(
    user_payload: dict[str, Any],
    verified_user: Any,
    env: Any,
    login_user: Any,
) -> tuple[dict[str, str], dict[str, Any]]:
    """Promote the seeded account in the test database and log it in."""
    user = await verified_user()
    env.DB.connection.execute(
        "UPDATE users SET is_admin = 1 WHERE id = ?", (user["id"],)
    )
    login = await login_user(user_payload["email"], user_payload["password"])
    assert login.status_code == 200, login.text
    return {"Authorization": f"Bearer {login.json()['access_token']}"}, user


async def test_admin_user_list_has_stable_cursor_and_email_filter(
    client: httpx.AsyncClient,
    user_payload: dict[str, Any],
    verified_user: Any,
    env: Any,
    login_user: Any,
) -> None:
    """Admin list pages are ID ordered and support exact normalized email."""
    headers, admin = await _admin_headers(
        user_payload, verified_user, env, login_user
    )
    second = await verified_user(
        first_name="Grace", last_name="Hopper", email="grace@example.com"
    )
    third = await verified_user(
        first_name="Katherine",
        last_name="Johnson",
        email="katherine@example.com",
    )

    first_page = await client.get(
        "/v1/users", headers=headers, params={"limit": 1}
    )
    assert first_page.status_code == 200, first_page.text
    first_data = first_page.json()
    assert first_data["limit"] == 1
    assert len(first_data["items"]) == 1
    assert first_data["next_cursor"] is not None

    second_page = await client.get(
        "/v1/users",
        headers=headers,
        params={"limit": 1, "cursor": first_data["next_cursor"]},
    )
    assert second_page.status_code == 200, second_page.text
    second_data = second_page.json()
    assert second_data["next_cursor"] is not None

    final_page = await client.get(
        "/v1/users",
        headers=headers,
        params={"limit": 1, "cursor": second_data["next_cursor"]},
    )
    assert final_page.status_code == 200, final_page.text
    final_data = final_page.json()
    assert final_data["next_cursor"] is None

    ids = [
        page["items"][0]["id"] for page in (first_data, second_data, final_data)
    ]
    assert ids == sorted([admin["id"], second["id"], third["id"]])

    filtered = await client.get(
        "/v1/users",
        headers=headers,
        params={"email": "GRACE@EXAMPLE.COM"},
    )
    assert filtered.status_code == 200, filtered.text
    assert [item["id"] for item in filtered.json()["items"]] == [second["id"]]

    invalid_limit = await client.get(
        "/v1/users", headers=headers, params={"limit": 101}
    )
    assert invalid_limit.status_code == 422


async def test_admin_can_get_update_and_delete_users(
    client: httpx.AsyncClient,
    user_payload: dict[str, Any],
    verified_user: Any,
    env: Any,
    login_user: Any,
) -> None:
    """Admins can manage profile fields, activation, and account deletion."""
    headers, _ = await _admin_headers(
        user_payload, verified_user, env, login_user
    )
    target = await verified_user(
        first_name="Grace", last_name="Hopper", email="grace@example.com"
    )

    fetched = await client.get(f"/v1/users/{target['id']}", headers=headers)
    assert fetched.status_code == 200, fetched.text
    assert fetched.json()["email"] == "grace@example.com"

    updated = await client.patch(
        f"/v1/users/{target['id']}",
        headers=headers,
        json={"first_name": "  Admiral Grace ", "is_active": False},
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["first_name"] == "Admiral Grace"
    assert updated.json()["is_active"] is False

    row = env.DB.connection.execute(
        "SELECT token_version FROM users WHERE id = ?", (target["id"],)
    ).fetchone()
    assert row["token_version"] == 1
    inactive_profile = await client.get(
        f"/v1/users/{target['id']}", headers=headers
    )
    assert inactive_profile.status_code == 200
    assert inactive_profile.json()["is_active"] is False

    deleted = await client.delete(f"/v1/users/{target['id']}", headers=headers)
    assert deleted.status_code == 204
    missing = await client.get(f"/v1/users/{target['id']}", headers=headers)
    assert missing.status_code == 404
    assert missing.json()["error"]["code"] == "user_not_found"


async def test_non_admin_cannot_manage_users(
    client: httpx.AsyncClient,
    user_payload: dict[str, Any],
    verified_user: Any,
    login_user: Any,
) -> None:
    """Every admin user-management operation rejects regular users."""
    user = await verified_user()
    login = await login_user(user_payload["email"], user_payload["password"])
    headers = {"Authorization": f"Bearer {login.json()['access_token']}"}

    responses = [
        await client.get("/v1/users", headers=headers),
        await client.get(f"/v1/users/{user['id']}", headers=headers),
        await client.patch(
            f"/v1/users/{user['id']}",
            headers=headers,
            json={"first_name": "Changed"},
        ),
        await client.delete(f"/v1/users/{user['id']}", headers=headers),
    ]
    assert [response.status_code for response in responses] == [403] * 4
    assert all(
        response.json()["error"]["code"] == "admin_required"
        for response in responses
    )


async def test_deactivation_blocks_login_and_refresh(
    client: httpx.AsyncClient,
    user_payload: dict[str, Any],
    verified_user: Any,
    env: Any,
    login_user: Any,
) -> None:
    """An admin deactivation immediately blocks both login and refresh."""
    headers, _ = await _admin_headers(
        user_payload, verified_user, env, login_user
    )
    target = await verified_user(
        first_name="Grace", last_name="Hopper", email="grace@example.com"
    )
    login = await login_user(target["email"], PASSWORD)
    assert login.status_code == 200, login.text
    tokens = login.json()

    deactivated = await client.patch(
        f"/v1/users/{target['id']}",
        headers=headers,
        json={"is_active": False},
    )
    assert deactivated.status_code == 200, deactivated.text
    assert deactivated.json()["is_active"] is False

    blocked_login = await login_user(target["email"], PASSWORD)
    assert blocked_login.status_code == 403
    assert blocked_login.json()["error"]["code"] == "account_inactive"

    blocked_refresh = await client.post(
        "/v1/refresh", json={"refresh_token": tokens["refresh_token"]}
    )
    assert blocked_refresh.status_code == 401
    assert blocked_refresh.json()["error"]["code"] == "invalid_refresh_token"


async def test_permanent_admin_cannot_be_deactivated_deleted_or_demoted(
    client: httpx.AsyncClient,
    user_payload: dict[str, Any],
    verified_user: Any,
    env: Any,
    login_user: Any,
) -> None:
    """Permanent-admin safeguards hold through the admin management API."""
    headers, admin = await _admin_headers(
        user_payload, verified_user, env, login_user
    )

    deactivated = await client.patch(
        f"/v1/users/{admin['id']}",
        headers=headers,
        json={"is_active": False},
    )
    assert deactivated.status_code == 403
    assert deactivated.json()["error"]["code"] == "admin_protected"

    deleted = await client.delete(f"/v1/users/{admin['id']}", headers=headers)
    assert deleted.status_code == 403
    assert deleted.json()["error"]["code"] == "admin_protected"

    demoted = await client.patch(
        f"/v1/users/{admin['id']}",
        headers=headers,
        json={"is_admin": False},
    )
    assert demoted.status_code == 403
    assert demoted.json()["error"]["code"] == "admin_protected"

    row = env.DB.connection.execute(
        "SELECT is_admin, is_active FROM users WHERE id = ?", (admin["id"],)
    ).fetchone()
    assert row["is_admin"] == 1
    assert row["is_active"] == 1


async def test_admin_can_promote_user_but_promotion_is_permanent(
    client: httpx.AsyncClient,
    user_payload: dict[str, Any],
    verified_user: Any,
    env: Any,
    login_user: Any,
) -> None:
    """Admin promotion is supported, but the permanent admin cannot demote."""
    headers, _ = await _admin_headers(
        user_payload, verified_user, env, login_user
    )
    target = await verified_user(
        first_name="Grace", last_name="Hopper", email="grace@example.com"
    )

    promoted = await client.patch(
        f"/v1/users/{target['id']}",
        headers=headers,
        json={"is_admin": True},
    )
    assert promoted.status_code == 200, promoted.text
    assert promoted.json()["is_admin"] is True

    demoted = await client.patch(
        f"/v1/users/{target['id']}",
        headers=headers,
        json={"is_admin": False},
    )
    assert demoted.status_code == 403
    assert demoted.json()["error"]["code"] == "admin_protected"

    row = env.DB.connection.execute(
        "SELECT is_admin FROM users WHERE id = ?", (target["id"],)
    ).fetchone()
    assert row["is_admin"] == 1
