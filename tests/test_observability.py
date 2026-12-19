"""Structured security-event logging tests."""

from __future__ import annotations

import logging
from types import SimpleNamespace
from typing import Any, cast

import httpx
import pytest

from auth_thavarshan_com.core.observability import (
    clear_request_id,
    email_fingerprint,
    log_event,
    set_request_id,
)
from auth_thavarshan_com.services import email_delivery

AUTH_LOGGER = "auth_thavarshan_com.services.authentication"
SESSION_LOGGER = "auth_thavarshan_com.services.sessions"
EMAIL_LOGGER = "auth_thavarshan_com.services.email_delivery"


def _records(caplog: Any, event: str) -> list[Any]:
    return [r for r in caplog.records if r.getMessage() == event]


def _assert_no_secrets(record: Any, *secrets: str) -> None:
    log_record = cast("logging.LogRecord", record)
    haystack = record.getMessage() + " " + str(vars(log_record))
    for secret in secrets:
        assert secret not in haystack


def test_email_fingerprint_normalizes_without_exposing_address() -> None:
    """Fingerprints are stable across case/whitespace and are not the email."""
    fingerprint = email_fingerprint("Ada@Example.COM")
    assert fingerprint == email_fingerprint(" ada@example.com ")
    assert fingerprint != "ada@example.com"
    assert len(fingerprint) == 64


def test_log_event_drops_reserved_and_duplicate_keys(caplog: Any) -> None:
    """Reserved LogRecord attributes in fields cannot corrupt the record."""
    logger = logging.getLogger("auth_thavarshan_com.test")
    with caplog.at_level(logging.INFO, logger=logger.name):
        log_event(
            logger,
            "test.event",
            fields={"name": "spoofed", "event": "spoofed", "user_id": "u-1"},
        )
    [record] = _records(caplog, "test.event")
    assert record.name == logger.name
    assert record.event == "test.event"
    assert record.user_id == "u-1"


def test_log_event_carries_current_request_id(caplog: Any) -> None:
    """The context request id is attached when one is bound."""
    logger = logging.getLogger("auth_thavarshan_com.test")
    set_request_id("req-123")
    try:
        with caplog.at_level(logging.INFO, logger=logger.name):
            log_event(logger, "test.event")
    finally:
        clear_request_id()
    [record] = _records(caplog, "test.event")
    assert record.request_id == "req-123"


async def test_login_success_emits_event(
    user_payload: dict[str, Any],
    verified_user: Any,
    login_user: Any,
    caplog: Any,
) -> None:
    """A successful login is countable without logging the raw email."""
    user = await verified_user()
    with caplog.at_level(logging.INFO, logger=AUTH_LOGGER):
        response = await login_user(
            user_payload["email"], user_payload["password"]
        )
    assert response.status_code == 200, response.text
    [record] = _records(caplog, "auth.login_succeeded")
    assert record.user_id == user["id"]
    assert record.email_hash == email_fingerprint(user_payload["email"])
    _assert_no_secrets(record, user_payload["email"], user_payload["password"])


async def test_login_bad_password_emits_event_with_request_id(
    client: httpx.AsyncClient,
    user_payload: dict[str, Any],
    verified_user: Any,
    caplog: Any,
) -> None:
    """Repeated failed logins are queryable per account fingerprint."""
    user = await verified_user()
    wrong_password = "Wr0ng-Passw0rd!2026"
    with caplog.at_level(logging.WARNING, logger=AUTH_LOGGER):
        response = await client.post(
            "/v1/login",
            json={"email": user_payload["email"], "password": wrong_password},
        )
    assert response.status_code == 401, response.text
    [record] = _records(caplog, "auth.login_failed")
    assert record.reason == "bad_password"
    assert record.user_id == user["id"]
    assert record.email_hash == email_fingerprint(user_payload["email"])
    assert record.request_id == response.headers["x-request-id"]
    _assert_no_secrets(
        record, user_payload["email"], wrong_password, user_payload["password"]
    )


async def test_login_unknown_account_emits_event(
    user_payload: dict[str, Any], login_user: Any, caplog: Any
) -> None:
    """Unknown-account failures are events too, without a user id."""
    with caplog.at_level(logging.WARNING, logger=AUTH_LOGGER):
        response = await login_user(
            "ghost@example.com", user_payload["password"]
        )
    assert response.status_code == 401, response.text
    [record] = _records(caplog, "auth.login_failed")
    assert record.reason == "unknown_account"
    assert not hasattr(record, "user_id")


async def test_refresh_reuse_emits_event_without_token(
    client: httpx.AsyncClient,
    user_payload: dict[str, Any],
    verified_user: Any,
    login_user: Any,
    caplog: Any,
) -> None:
    """Refresh-token reuse is a queryable security event."""
    user = await verified_user()
    login = await login_user(user_payload["email"], user_payload["password"])
    assert login.status_code == 200, login.text
    first_token = login.json()["refresh_token"]
    rotated = await client.post(
        "/v1/refresh", json={"refresh_token": first_token}
    )
    assert rotated.status_code == 200, rotated.text

    with caplog.at_level(logging.WARNING, logger=SESSION_LOGGER):
        reused = await client.post(
            "/v1/refresh", json={"refresh_token": first_token}
        )
    assert reused.status_code == 401, reused.text
    [record] = _records(caplog, "auth.refresh_reuse_detected")
    assert record.reason == "revoked_token_reuse"
    assert record.user_id == user["id"]
    assert record.family_id
    _assert_no_secrets(record, first_token)


async def test_email_delivery_not_configured_emits_event(
    caplog: Any,
) -> None:
    """Missing production email config is a countable delivery failure."""
    from auth_thavarshan_com.contracts.errors import EmailDeliveryError
    from conftest import REAL_SEND_VERIFICATION_EMAIL

    env = SimpleNamespace(ENVIRONMENT="production")
    with (
        caplog.at_level(logging.WARNING, logger=EMAIL_LOGGER),
        pytest.raises(EmailDeliveryError),
    ):
        await REAL_SEND_VERIFICATION_EMAIL(
            env, to_email="ada@example.com", token="secret-token-value"
        )
    [record] = _records(caplog, "email.delivery_failed")
    assert record.reason == "not_configured"
    _assert_no_secrets(record, "secret-token-value", "ada@example.com")


async def test_email_delivery_transport_failure_emits_event(
    caplog: Any, monkeypatch: Any
) -> None:
    """Provider failures are delivery failures, logged without the URL."""
    from auth_thavarshan_com.contracts.errors import EmailDeliveryError
    from conftest import REAL_SEND_VERIFICATION_EMAIL

    async def failing_post(api_key: str, payload: dict[str, Any]) -> None:
        raise EmailDeliveryError("provider unavailable")

    monkeypatch.setattr(email_delivery, "_post_resend", failing_post)
    env = SimpleNamespace(
        ENVIRONMENT="production",
        RESEND_API_KEY="re_test",
        EMAIL_FROM="verify@example.com",
    )
    with (
        caplog.at_level(logging.WARNING, logger=EMAIL_LOGGER),
        pytest.raises(EmailDeliveryError),
    ):
        await REAL_SEND_VERIFICATION_EMAIL(
            env, to_email="ada@example.com", token="secret-token-value"
        )
    [record] = _records(caplog, "email.delivery_failed")
    assert record.reason == "transport_failed"
    _assert_no_secrets(record, "secret-token-value", "re_test")
