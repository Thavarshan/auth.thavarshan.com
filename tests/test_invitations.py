"""Administrator invitations and one-time password setup tests."""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

import httpx
import pytest

from auth_thavarshan_com.contracts.errors import EmailDeliveryError
from auth_thavarshan_com.core.time import to_iso, utc_now
from auth_thavarshan_com.security.tokens.opaque import hash_token
from auth_thavarshan_com.services import email_delivery

PASSWORD = "Invited-Us3r-Password!2026"
REAL_SEND_INVITATION_EMAIL = email_delivery.send_invitation_email


def _auth(access_token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {access_token}"}


async def _admin_token(
    *,
    env: Any,
    user_payload: dict[str, Any],
    verified_user: Any,
    login_user: Any,
) -> str:
    """Create an administrator and return its bearer token."""
    admin = await verified_user()
    env.DB.connection.execute(
        "UPDATE users SET is_admin = 1 WHERE id = ?", (admin["id"],)
    )
    response = await login_user(user_payload["email"], user_payload["password"])
    assert response.status_code == 200, response.text
    return response.json()["access_token"]


def _invitation_payload() -> dict[str, Any]:
    return {
        "first_name": "Grace",
        "last_name": "Hopper",
        "email": "grace@example.com",
        "phone": "+14155552672",
        "date_of_birth": "1980-03-15",
    }


async def test_invitation_setup_verifies_email_and_consumes_token(
    client: httpx.AsyncClient,
    env: Any,
    user_payload: dict[str, Any],
    verified_user: Any,
    login_user: Any,
    invitation_outbox: list[tuple[str, str]],
) -> None:
    """A valid setup link sets credentials and verifies the invited address."""
    admin_token = await _admin_token(
        env=env,
        user_payload=user_payload,
        verified_user=verified_user,
        login_user=login_user,
    )
    created = await client.post(
        "/v1/invitations",
        headers=_auth(admin_token),
        json=_invitation_payload(),
    )
    assert created.status_code == 202, created.text
    result = created.json()
    assert result["email"] == "grace@example.com"
    assert result["email_sent"] is True
    assert len(invitation_outbox) == 1
    recipient, raw_token = invitation_outbox[0]
    assert recipient == "grace@example.com"

    invitation = env.DB.connection.execute(
        "SELECT invitations.token_hash, invitations.expires_at, "
        "invitations.created_at, users.id, users.email_verified_at "
        "FROM invitations "
        "JOIN users ON users.id = invitations.user_id WHERE invitations.id = ?",
        (result["id"],),
    ).fetchone()
    assert invitation["token_hash"] == hash_token(raw_token)
    assert invitation["token_hash"] != raw_token
    assert invitation["email_verified_at"] is None
    created_at = datetime.fromisoformat(
        invitation["created_at"].replace("Z", "+00:00")
    )
    expires_at = datetime.fromisoformat(
        invitation["expires_at"].replace("Z", "+00:00")
    )
    assert expires_at - created_at == timedelta(hours=72)

    setup = await client.post(
        "/v1/password/setup",
        json={"token": raw_token, "password": PASSWORD},
    )
    assert setup.status_code == 200, setup.text
    assert setup.json()["message"] == "Password set and email verified"
    user = env.DB.connection.execute(
        "SELECT email_verified_at FROM users WHERE id = ?",
        (invitation["id"],),
    ).fetchone()
    assert user["email_verified_at"] is not None
    consumed = env.DB.connection.execute(
        "SELECT used_at FROM invitations WHERE id = ?", (result["id"],)
    ).fetchone()
    assert consumed["used_at"] is not None
    assert (await login_user("grace@example.com", PASSWORD)).status_code == 200

    reused = await client.post(
        "/v1/password/setup",
        json={"token": raw_token, "password": PASSWORD},
    )
    assert reused.status_code == 400
    assert reused.json()["error"]["code"] == "invalid_password_setup_token"


async def test_resend_invalidates_old_link_and_is_refused_after_setup(
    client: httpx.AsyncClient,
    env: Any,
    user_payload: dict[str, Any],
    verified_user: Any,
    login_user: Any,
    invitation_outbox: list[tuple[str, str]],
) -> None:
    """Resending replaces links and accepted invites cannot be resent."""
    admin_token = await _admin_token(
        env=env,
        user_payload=user_payload,
        verified_user=verified_user,
        login_user=login_user,
    )
    created = await client.post(
        "/v1/invitations",
        headers=_auth(admin_token),
        json=_invitation_payload(),
    )
    invitation_id = created.json()["id"]
    old_token = invitation_outbox[-1][1]

    resent = await client.post(
        f"/v1/invitations/{invitation_id}/resend",
        headers=_auth(admin_token),
    )
    assert resent.status_code == 202, resent.text
    assert resent.json()["email_sent"] is True
    new_token = invitation_outbox[-1][1]
    assert new_token != old_token

    old_setup = await client.post(
        "/v1/password/setup",
        json={"token": old_token, "password": PASSWORD},
    )
    assert old_setup.status_code == 400

    new_setup = await client.post(
        "/v1/password/setup",
        json={"token": new_token, "password": PASSWORD},
    )
    assert new_setup.status_code == 200, new_setup.text
    rejected_resend = await client.post(
        f"/v1/invitations/{invitation_id}/resend",
        headers=_auth(admin_token),
    )
    assert rejected_resend.status_code == 409
    assert (
        rejected_resend.json()["error"]["code"] == "invitation_already_accepted"
    )


async def test_password_setup_rejects_expired_and_weak_requests(
    client: httpx.AsyncClient,
    env: Any,
    user_payload: dict[str, Any],
    verified_user: Any,
    login_user: Any,
    invitation_outbox: list[tuple[str, str]],
) -> None:
    """Expired setup links fail clearly and weak passwords are rejected."""
    admin_token = await _admin_token(
        env=env,
        user_payload=user_payload,
        verified_user=verified_user,
        login_user=login_user,
    )
    created = await client.post(
        "/v1/invitations",
        headers=_auth(admin_token),
        json=_invitation_payload(),
    )
    token = invitation_outbox[-1][1]
    weak = await client.post(
        "/v1/password/setup", json={"token": token, "password": "weak"}
    )
    assert weak.status_code == 422
    assert weak.json()["error"]["code"] == "validation_error"

    env.DB.connection.execute(
        "UPDATE invitations SET expires_at = ? WHERE id = ?",
        (
            to_iso(utc_now() - timedelta(seconds=1)),
            created.json()["id"],
        ),
    )
    expired = await client.post(
        "/v1/password/setup", json={"token": token, "password": PASSWORD}
    )
    assert expired.status_code == 400
    assert expired.json()["error"]["code"] == "invalid_password_setup_token"


async def test_invitation_endpoints_require_admin_and_are_rate_limited(
    client: httpx.AsyncClient,
    env: Any,
    user_payload: dict[str, Any],
    verified_user: Any,
    login_user: Any,
) -> None:
    """Non-admins are forbidden and setup attempts use an IP rate limit."""
    await verified_user()
    login = await login_user(user_payload["email"], user_payload["password"])
    response = await client.post(
        "/v1/invitations",
        headers=_auth(login.json()["access_token"]),
        json=_invitation_payload(),
    )
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "admin_required"

    env.RATE_LIMIT_INVITATION_IP_MAX = "1"
    headers = {"CF-Connecting-IP": "203.0.113.47"}
    first = await client.post(
        "/v1/password/setup",
        headers=headers,
        json={"token": "invalid-token", "password": PASSWORD},
    )
    assert first.status_code == 400
    limited = await client.post(
        "/v1/password/setup",
        headers=headers,
        json={"token": "invalid-token", "password": PASSWORD},
    )
    assert limited.status_code == 429
    assert limited.headers["retry-after"]


async def test_invitation_creation_rolls_back_when_email_delivery_fails(
    client: httpx.AsyncClient,
    env: Any,
    user_payload: dict[str, Any],
    verified_user: Any,
    login_user: Any,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A failed delivery does not leave an unusable account behind."""
    admin_token = await _admin_token(
        env=env,
        user_payload=user_payload,
        verified_user=verified_user,
        login_user=login_user,
    )

    async def fail_delivery(_env: Any, *, to_email: str, token: str) -> bool:
        raise EmailDeliveryError("simulated delivery failure")

    monkeypatch.setattr(email_delivery, "send_invitation_email", fail_delivery)
    response = await client.post(
        "/v1/invitations",
        headers=_auth(admin_token),
        json=_invitation_payload(),
    )
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "email_delivery_failed"
    assert (
        env.DB.connection.execute(
            "SELECT COUNT(*) FROM users WHERE email = 'grace@example.com'"
        ).fetchone()[0]
        == 0
    )
    assert (
        env.DB.connection.execute(
            "SELECT COUNT(*) FROM invitations"
        ).fetchone()[0]
        == 0
    )


async def test_invitation_delivery_uses_configured_setup_url(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The invitation email uses the configured URL and quotes the token."""
    from types import SimpleNamespace

    sent: list[dict[str, Any]] = []

    async def capture(_api_key: str, payload: dict[str, Any]) -> None:
        sent.append(payload)

    monkeypatch.setattr(email_delivery, "_post_resend", capture)
    env = SimpleNamespace(
        RESEND_API_KEY="re_test",
        EMAIL_FROM="auth@example.com",
        INVITATION_SETUP_URL="https://app.example.com/setup",
    )
    await REAL_SEND_INVITATION_EMAIL(
        env, to_email="grace@example.com", token="one/time"
    )
    assert "https://app.example.com/setup?token=one%2Ftime" in sent[0]["text"]
    assert sent[0]["to"] == ["grace@example.com"]
