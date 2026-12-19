"""Webhook outbox delivery and account-email tests."""

from __future__ import annotations

import base64
import json
import logging
from datetime import UTC
from typing import Any

import httpx
from cryptography.hazmat.primitives.asymmetric.ed25519 import (
    Ed25519PublicKey,
)

from auth_thavarshan_com.api.providers import run_webhook_delivery
from auth_thavarshan_com.services import email_delivery
from auth_thavarshan_com.services import webhooks as webhooks_module
from auth_thavarshan_com.services.webhooks import webhook_urls

WEBHOOK_LOGGER = "auth_thavarshan_com.services.webhooks"


def _enable_webhooks(
    env: Any, urls: str = "https://consumer.test/hook"
) -> None:
    env.WEBHOOK_URLS = urls


def _deliveries(env: Any) -> list[dict[str, Any]]:
    rows = env.DB.connection.execute(
        "SELECT * FROM webhook_deliveries ORDER BY created_at, rowid"
    ).fetchall()
    return [dict(row) for row in rows]


def _capture_transport(
    monkeypatch: Any, status: int = 200
) -> list[dict[str, Any]]:
    calls: list[dict[str, Any]] = []

    async def fake_deliver(url: str, body: str, headers: dict[str, str]) -> int:
        calls.append({"url": url, "body": body, "headers": headers})
        return status

    monkeypatch.setattr(webhooks_module, "_deliver_http", fake_deliver)
    return calls


def _capture_resend(monkeypatch: Any) -> list[dict[str, Any]]:
    payloads: list[dict[str, Any]] = []

    async def fake_post(api_key: str, payload: dict[str, Any]) -> None:
        payloads.append(payload)

    monkeypatch.setattr(email_delivery, "_post_resend", fake_post)
    return payloads


def _production_email(env: Any) -> None:
    env.ENVIRONMENT = "production"
    env.RESEND_API_KEY = "re_test"
    env.EMAIL_FROM = "verify@example.com"


def _b64url_decode(value: str) -> bytes:
    return base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))


async def _headers(
    login_user: Any, user_payload: dict[str, Any]
) -> dict[str, str]:
    login = await login_user(user_payload["email"], user_payload["password"])
    assert login.status_code == 200, login.text
    return {"Authorization": f"Bearer {login.json()['access_token']}"}


def test_webhook_urls_parsing() -> None:
    """The URLs env var splits on commas and drops blanks."""
    from types import SimpleNamespace

    env = SimpleNamespace(WEBHOOK_URLS=" https://a.test , ,https://b.test ")
    assert webhook_urls(env) == ["https://a.test", "https://b.test"]
    assert webhook_urls(SimpleNamespace()) == []


async def test_no_urls_configured_no_deliveries(
    user_payload: dict[str, Any], register: Any, env: Any
) -> None:
    """Without WEBHOOK_URLS, lifecycle emission is a no-op."""
    response = await register()
    assert response.status_code == 201, response.text
    assert _deliveries(env) == []


async def test_register_enqueues_user_created(
    user_payload: dict[str, Any], register: Any, env: Any
) -> None:
    """Registration persists a pending user.created delivery."""
    _enable_webhooks(env)
    assert (await register()).status_code == 201
    [row] = _deliveries(env)
    assert row["event_type"] == "user.created"
    assert row["status"] == "pending"
    assert row["attempts"] == 0
    payload = json.loads(row["payload"])
    assert payload["id"] == row["event_id"]
    assert payload["type"] == "user.created"
    assert payload["created_at"]
    assert payload["data"]["email"] == "ada@example.com"
    assert payload["data"]["username"] == "ada-lovelace"
    assert "password_hash" not in payload["data"]


async def test_rolled_back_registration_enqueues_nothing(
    user_payload: dict[str, Any],
    client: httpx.AsyncClient,
    env: Any,
    monkeypatch: Any,
) -> None:
    """A registration rolled back on email failure emits no event."""
    from auth_thavarshan_com.contracts.errors import EmailDeliveryError

    async def fail_send(env: Any, *, to_email: str, token: str) -> bool:
        raise EmailDeliveryError("provider unavailable")

    _enable_webhooks(env)
    monkeypatch.setattr(email_delivery, "send_verification_email", fail_send)
    response = await client.post("/v1/register", json=user_payload)
    assert response.status_code == 503, response.text
    assert _deliveries(env) == []


async def test_delivery_signs_with_jwks_verifiable_key(
    client: httpx.AsyncClient,
    register: Any,
    env: Any,
    monkeypatch: Any,
) -> None:
    """Delivered webhooks are Ed25519-signed verifiable from the JWKS."""
    _enable_webhooks(env)
    assert (await register()).status_code == 201
    calls = _capture_transport(monkeypatch)

    await run_webhook_delivery(env)

    [row] = _deliveries(env)
    assert row["status"] == "delivered"
    assert row["delivered_at"] is not None
    [call] = calls
    assert call["url"] == "https://consumer.test/hook"
    assert call["body"] == row["payload"]
    header = call["headers"]["Auth-Webhook-Signature"]
    fields = dict(part.split("=", 1) for part in header.split(","))
    assert fields["kid"]
    signature = base64.b64decode(fields["v1"])

    jwks = await client.get("/.well-known/jwks.json")
    assert jwks.status_code == 200, jwks.text
    [key] = jwks.json()["keys"]
    assert key["kid"] == fields["kid"]
    public_key = Ed25519PublicKey.from_public_bytes(_b64url_decode(key["x"]))
    public_key.verify(signature, f"{fields['t']}.{call['body']}".encode())


async def test_delivery_retries_with_backoff_on_http_500(
    register: Any, env: Any, monkeypatch: Any, caplog: Any
) -> None:
    """A 500 reschedules the delivery instead of dropping it."""
    _enable_webhooks(env)
    assert (await register()).status_code == 201
    _capture_transport(monkeypatch, status=500)

    with caplog.at_level(logging.WARNING, logger=WEBHOOK_LOGGER):
        await run_webhook_delivery(env)

    [row] = _deliveries(env)
    assert row["status"] == "pending"
    assert row["attempts"] == 1
    assert row["last_error"] == "http_500"
    assert row["next_attempt_at"] > row["created_at"]
    [record] = [
        r for r in caplog.records if r.getMessage() == "webhook.delivery_failed"
    ]
    assert record.event_id == row["event_id"]
    assert record.attempts == 1


async def test_delivery_dead_letters_after_max_attempts(
    register: Any, env: Any, monkeypatch: Any, caplog: Any
) -> None:
    """Exhausted deliveries become dead and stay queryable."""
    _enable_webhooks(env)
    assert (await register()).status_code == 201

    async def boom(url: str, body: str, headers: dict[str, str]) -> int:
        raise RuntimeError("connection refused")

    monkeypatch.setattr(webhooks_module, "_deliver_http", boom)
    env.DB.connection.execute("UPDATE webhook_deliveries SET attempts = 7")

    with caplog.at_level(logging.ERROR, logger=WEBHOOK_LOGGER):
        await run_webhook_delivery(env)

    [row] = _deliveries(env)
    assert row["status"] == "dead"
    assert row["attempts"] == 8
    assert row["last_error"] is not None
    assert "RuntimeError" in row["last_error"]
    messages = [r.getMessage() for r in caplog.records]
    assert "webhook.delivery_dead" in messages


async def test_multiple_urls_share_event_id(register: Any, env: Any) -> None:
    """Each configured URL gets its own row under one event id."""
    _enable_webhooks(env, "https://a.test/h, https://b.test/h")
    assert (await register()).status_code == 201
    rows = _deliveries(env)
    assert len(rows) == 2
    assert rows[0]["event_id"] == rows[1]["event_id"]
    assert {row["url"] for row in rows} == {
        "https://a.test/h",
        "https://b.test/h",
    }


async def test_verify_emits_event_and_sends_welcome_email(
    register: Any,
    client: httpx.AsyncClient,
    env: Any,
    outbox: list[tuple[str, str]],
    monkeypatch: Any,
) -> None:
    """Verification emits user.verified and sends the welcome email."""
    _enable_webhooks(env)
    _production_email(env)
    payloads = _capture_resend(monkeypatch)
    assert (await register()).status_code == 201

    token = outbox[-1][1]
    verified = await client.post("/v1/verify-email", json={"token": token})
    assert verified.status_code == 200, verified.text

    types = [row["event_type"] for row in _deliveries(env)]
    assert types == ["user.created", "user.verified"]
    [payload] = payloads
    assert payload["to"] == ["ada@example.com"]
    assert payload["subject"] == "Welcome to auth.thavarshan.com"


async def test_account_email_failure_is_best_effort(
    client: httpx.AsyncClient,
    env: Any,
    register: Any,
    outbox: list[tuple[str, str]],
    login_user: Any,
    user_payload: dict[str, Any],
) -> None:
    """Missing email config never blocks verify or profile updates."""
    _enable_webhooks(env)
    env.ENVIRONMENT = "production"  # no RESEND_API_KEY / EMAIL_FROM attrs
    assert (await register()).status_code == 201

    verified = await client.post(
        "/v1/verify-email", json={"token": outbox[-1][1]}
    )
    assert verified.status_code == 200, verified.text

    headers = await _headers(login_user, user_payload)
    patched = await client.patch(
        "/v1/me", headers=headers, json={"phone": "+14155550000"}
    )
    assert patched.status_code == 200, patched.text


async def test_profile_update_emits_event_and_email(
    client: httpx.AsyncClient,
    env: Any,
    verified_user: Any,
    login_user: Any,
    user_payload: dict[str, Any],
    monkeypatch: Any,
) -> None:
    """PATCH emits user.updated with changed fields and sends a notice."""
    _enable_webhooks(env)
    _production_email(env)
    payloads = _capture_resend(monkeypatch)
    await verified_user()
    payloads.clear()
    headers = await _headers(login_user, user_payload)

    response = await client.patch(
        "/v1/me", headers=headers, json={"phone": "+14155559999"}
    )
    assert response.status_code == 200, response.text

    updated = [
        row for row in _deliveries(env) if row["event_type"] == "user.updated"
    ]
    [row] = updated
    data = json.loads(row["payload"])["data"]
    assert data["changed_fields"] == ["phone"]
    assert data["phone"] == "+14155559999"
    [payload] = payloads
    assert "profile was updated" in payload["subject"]


async def test_delete_emits_event_and_email(
    client: httpx.AsyncClient,
    env: Any,
    verified_user: Any,
    login_user: Any,
    user_payload: dict[str, Any],
    monkeypatch: Any,
) -> None:
    """DELETE emits user.deleted with the final snapshot and an email."""
    _enable_webhooks(env)
    _production_email(env)
    payloads = _capture_resend(monkeypatch)
    await verified_user()
    payloads.clear()
    headers = await _headers(login_user, user_payload)

    response = await client.delete("/v1/me", headers=headers)
    assert response.status_code == 204, response.text

    deleted = [
        row for row in _deliveries(env) if row["event_type"] == "user.deleted"
    ]
    [row] = deleted
    assert json.loads(row["payload"])["data"]["email"] == "ada@example.com"
    [payload] = payloads
    assert "deleted" in payload["subject"]


async def test_logout_emits_session_revoked(
    client: httpx.AsyncClient,
    env: Any,
    verified_user: Any,
    login_user: Any,
    user_payload: dict[str, Any],
) -> None:
    """Single logout emits session.revoked scoped to the session."""
    _enable_webhooks(env)
    await verified_user()
    login = await login_user(user_payload["email"], user_payload["password"])
    assert login.status_code == 200, login.text
    env.DB.connection.execute("DELETE FROM webhook_deliveries")

    response = await client.post(
        "/v1/logout", json={"refresh_token": login.json()["refresh_token"]}
    )
    assert response.status_code == 204, response.text

    [row] = _deliveries(env)
    assert row["event_type"] == "session.revoked"
    data = json.loads(row["payload"])["data"]
    assert data["scope"] == "session"
    assert data["family_id"]
    assert data["user_id"]


async def test_logout_all_emits_session_revoked_all(
    client: httpx.AsyncClient,
    env: Any,
    verified_user: Any,
    login_user: Any,
    user_payload: dict[str, Any],
) -> None:
    """Logout-all emits one session.revoked scoped to all sessions."""
    _enable_webhooks(env)
    await verified_user()
    headers = await _headers(login_user, user_payload)
    env.DB.connection.execute("DELETE FROM webhook_deliveries")

    response = await client.post("/v1/logout-all", headers=headers)
    assert response.status_code == 204, response.text

    [row] = _deliveries(env)
    data = json.loads(row["payload"])["data"]
    assert data["scope"] == "all"
    assert data["token_version"] == 1
    assert "family_id" not in data


async def test_enqueue_failure_is_logged_not_fatal(
    register: Any, env: Any, caplog: Any, monkeypatch: Any
) -> None:
    """An outbox write failure logs an event but registration succeeds."""
    _enable_webhooks(env)

    async def broken_enqueue(self: Any, **kwargs: Any) -> None:
        raise RuntimeError("d1 write failed")

    from auth_thavarshan_com.repositories.d1_webhook_repository import (
        D1WebhookRepository,
    )

    monkeypatch.setattr(D1WebhookRepository, "enqueue", broken_enqueue)
    with caplog.at_level(logging.ERROR, logger=WEBHOOK_LOGGER):
        response = await register()
    assert response.status_code == 201, response.text
    messages = [r.getMessage() for r in caplog.records]
    assert "webhook.enqueue_failed" in messages


async def test_refresh_reuse_emits_session_revoked_family(
    client: httpx.AsyncClient,
    env: Any,
    verified_user: Any,
    login_user: Any,
    user_payload: dict[str, Any],
) -> None:
    """Refresh token reuse emits session.revoked scoped to family."""
    _enable_webhooks(env)
    user = await verified_user()
    login = await login_user(user_payload["email"], user_payload["password"])
    assert login.status_code == 200, login.text
    first_token = login.json()["refresh_token"]

    rotated = await client.post(
        "/v1/refresh", json={"refresh_token": first_token}
    )
    assert rotated.status_code == 200, rotated.text
    env.DB.connection.execute("DELETE FROM webhook_deliveries")

    reused = await client.post(
        "/v1/refresh", json={"refresh_token": first_token}
    )
    assert reused.status_code == 401, reused.text

    [row] = _deliveries(env)
    assert row["event_type"] == "session.revoked"
    data = json.loads(row["payload"])["data"]
    assert data["scope"] == "family"
    assert data["user_id"] == user["id"]
    assert data["reason"] == "revoked_token_reuse"


async def test_deliver_due_leaves_retention_cleanup_to_daily_cron(
    env: Any, monkeypatch: Any
) -> None:
    """Per-minute delivery does not spend its D1 write budget on purging."""
    from datetime import datetime

    from auth_thavarshan_com.core.time import to_iso
    from auth_thavarshan_com.repositories.d1_webhook_repository import (
        D1WebhookRepository,
    )

    _enable_webhooks(env)
    _capture_transport(monkeypatch, status=200)

    now_dt = datetime(2026, 12, 19, 12, 0, tzinfo=UTC)
    old_time = to_iso(datetime(2026, 12, 1, 0, 0, tzinfo=UTC))
    recent_time = to_iso(datetime(2026, 12, 18, 0, 0, tzinfo=UTC))

    insert_sql = (
        "INSERT INTO webhook_deliveries (id, event_id, event_type, url,"
        " payload, status, attempts, next_attempt_at, delivered_at,"
        " created_at, updated_at) VALUES (?, ?, 'user.updated',"
        " 'https://test/hook', '{}', ?, ?, ?, ?, ?, ?)"
    )
    env.DB.connection.execute(
        insert_sql,
        (
            "old-del",
            "e1",
            "delivered",
            1,
            old_time,
            old_time,
            old_time,
            old_time,
        ),
    )
    env.DB.connection.execute(
        insert_sql,
        (
            "rec-del",
            "e2",
            "delivered",
            1,
            recent_time,
            recent_time,
            recent_time,
            recent_time,
        ),
    )
    env.DB.connection.execute(
        insert_sql,
        (
            "old-dead",
            "e3",
            "dead",
            8,
            old_time,
            None,
            old_time,
            old_time,
        ),
    )

    service = webhooks_module.WebhookService(
        D1WebhookRepository(env.DB), urls=["https://test/hook"]
    )
    await service.deliver_due(env, now_dt=now_dt)

    remaining_ids = {r["id"] for r in _deliveries(env)}
    assert "old-del" in remaining_ids
    assert "rec-del" in remaining_ids
    assert "old-dead" in remaining_ids


async def test_concurrent_delivery_bounds(env: Any, monkeypatch: Any) -> None:
    """Multiple due webhooks are delivered concurrently up to limit."""
    import asyncio

    from auth_thavarshan_com.core.time import to_iso, utc_now
    from auth_thavarshan_com.repositories.d1_webhook_repository import (
        D1WebhookRepository,
    )

    _enable_webhooks(env)
    concurrency_record = {"current": 0, "max": 0}

    async def tracking_deliver(
        url: str, body: str, headers: dict[str, str]
    ) -> int:
        concurrency_record["current"] += 1
        concurrency_record["max"] = max(
            concurrency_record["max"], concurrency_record["current"]
        )
        await asyncio.sleep(0.01)
        concurrency_record["current"] -= 1
        return 200

    monkeypatch.setattr(webhooks_module, "_deliver_http", tracking_deliver)

    now = to_iso(utc_now())
    repo = D1WebhookRepository(env.DB)
    for i in range(10):
        await repo.enqueue(
            delivery_id=f"del-{i}",
            event_id=f"evt-{i}",
            event_type="user.created",
            url=f"https://test/hook-{i}",
            payload="{}",
            now=now,
        )

    service = webhooks_module.WebhookService(repo, urls=["https://test/hook"])
    delivered = await service.deliver_due(env)
    assert delivered == 10
    assert concurrency_record["max"] > 1
    assert concurrency_record["max"] <= webhooks_module.DELIVERY_CONCURRENCY


async def test_deliver_due_skips_key_resolution_when_idle(
    env: Any, monkeypatch: Any
) -> None:
    """Idle webhook delivery runs without resolving cryptographic keys."""
    from auth_thavarshan_com.repositories.d1_webhook_repository import (
        D1WebhookRepository,
    )

    repo = D1WebhookRepository(env.DB)
    service = webhooks_module.WebhookService(repo, urls=["https://test/hook"])

    def _unexpected_key_set(_env: Any) -> Any:
        raise AssertionError("key_set should not be called when idle")

    monkeypatch.setattr(webhooks_module, "key_set", _unexpected_key_set)

    delivered = await service.deliver_due(env)
    assert delivered == 0


async def test_deliver_due_handles_signing_key_error_when_rows_due(
    env: Any, monkeypatch: Any
) -> None:
    """When rows are due but keys fail, delivery logs and returns 0."""
    from auth_thavarshan_com.core.time import to_iso, utc_now
    from auth_thavarshan_com.repositories.d1_webhook_repository import (
        D1WebhookRepository,
    )

    now = to_iso(utc_now())
    repo = D1WebhookRepository(env.DB)
    await repo.enqueue(
        delivery_id="del-key-fail",
        event_id="evt-key-fail",
        event_type="user.created",
        url="https://test/hook",
        payload="{}",
        now=now,
    )
    service = webhooks_module.WebhookService(repo, urls=["https://test/hook"])

    def _failing_key_set(_env: Any) -> Any:
        raise RuntimeError("failed to load private key")

    monkeypatch.setattr(webhooks_module, "key_set", _failing_key_set)

    delivered = await service.deliver_due(env)
    assert delivered == 0
