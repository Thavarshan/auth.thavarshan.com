"""Admin flag and permanent-admin protection tests."""

from __future__ import annotations

import sqlite3
from typing import Any

import httpx
import pytest


async def test_me_reports_admin_status(
    client: httpx.AsyncClient,
    user_payload: dict[str, Any],
    verified_user: Any,
    login_user: Any,
    env: Any,
) -> None:
    """The public profile exposes the admin flag."""
    user = await verified_user()
    env.DB.connection.execute(
        "UPDATE users SET is_admin = 1 WHERE id = ?", (user["id"],)
    )
    login = await login_user(user_payload["email"], user_payload["password"])
    response = await client.get(
        "/v1/auth/me",
        headers={"Authorization": f"Bearer {login.json()['access_token']}"},
    )
    assert response.status_code == 200, response.text
    assert response.json()["is_admin"] is True


async def test_admin_cannot_be_deleted(verified_user: Any, env: Any) -> None:
    """Permanent admins are protected from deletion."""
    user = await verified_user()
    env.DB.connection.execute(
        "UPDATE users SET is_admin = 1 WHERE id = ?", (user["id"],)
    )
    with pytest.raises(sqlite3.IntegrityError, match="Cannot delete"):
        env.DB.connection.execute(
            "DELETE FROM users WHERE id = ?", (user["id"],)
        )


async def test_admin_cannot_be_deactivated(
    verified_user: Any, env: Any
) -> None:
    """Permanent admins are protected from deactivation."""
    user = await verified_user()
    env.DB.connection.execute(
        "UPDATE users SET is_admin = 1 WHERE id = ?", (user["id"],)
    )
    with pytest.raises(sqlite3.IntegrityError, match="Cannot deactivate"):
        env.DB.connection.execute(
            "UPDATE users SET is_active = 0 WHERE id = ?", (user["id"],)
        )


async def test_admin_cannot_be_demoted(verified_user: Any, env: Any) -> None:
    """Permanent admins are protected from demotion."""
    user = await verified_user()
    env.DB.connection.execute(
        "UPDATE users SET is_admin = 1 WHERE id = ?", (user["id"],)
    )
    with pytest.raises(sqlite3.IntegrityError, match="Cannot deactivate"):
        env.DB.connection.execute(
            "UPDATE users SET is_admin = 0 WHERE id = ?", (user["id"],)
        )
