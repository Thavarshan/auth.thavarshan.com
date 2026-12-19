"""Outbound signed webhooks for account lifecycle events.

Emitting services call :meth:`WebhookService.emit` after their state
change commits; deliveries are persisted in the D1 outbox and sent
asynchronously by the scheduled handler. Delivery is at-least-once:
each payload carries a stable event ``id`` that consumers dedupe on,
and failed deliveries retry with exponential backoff until they are
delivered or dead-lettered.

Signatures are Ed25519 over ``"<timestamp>.<payload>"`` with the
active JWT signing key, sent as
``Auth-Webhook-Signature: t=<unix>,kid=<kid>,v1=<base64>`` so
consumers can verify them with the public keys from
``/.well-known/jwks.json``.
"""

from __future__ import annotations

import asyncio
import base64
import importlib
import json
import logging
import uuid
from typing import TYPE_CHECKING, Any
from urllib.error import HTTPError
from urllib.request import Request as UrlRequest
from urllib.request import urlopen

from auth_thavarshan_com.core.environment import env_value
from auth_thavarshan_com.core.observability import log_event
from auth_thavarshan_com.core.time import add_seconds, to_iso, utc_now
from auth_thavarshan_com.security.tokens.keys import key_set

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence
    from datetime import datetime

    from auth_thavarshan_com.contracts.protocols.webhook_repository import (
        WebhookRepository,
    )
    from auth_thavarshan_com.contracts.values.signing_key import SigningKey

logger = logging.getLogger(__name__)

MAX_ATTEMPTS = 8
BASE_DELAY_SECONDS = 60
MAX_DELAY_SECONDS = 24 * 60 * 60
DELIVERY_BATCH_SIZE = 25
DELIVERY_CONCURRENCY = 5
RETENTION_DAYS = 14
SIGNATURE_HEADER = "Auth-Webhook-Signature"


def webhook_urls(env: Any) -> list[str]:
    """Parse the comma-separated ``WEBHOOK_URLS`` environment value."""
    raw = env_value(env, "WEBHOOK_URLS", "") or ""
    return [url.strip() for url in raw.split(",") if url.strip()]


def _post_webhook_stdlib(url: str, body: bytes, headers: dict[str, str]) -> int:
    """POST a webhook with the standard library and return the status."""
    request = UrlRequest(  # noqa: S310
        url, data=body, headers=headers, method="POST"
    )
    try:
        with urlopen(request, timeout=10) as response:  # noqa: S310
            return int(response.status)
    except HTTPError as exc:
        return int(exc.code)


async def _deliver_http(url: str, body: str, headers: dict[str, str]) -> int:
    """POST a webhook using Worker fetch or the local stdlib fallback.

    Returns the HTTP status code. Transport failures raise, leaving
    the caller to record the failed attempt.
    """
    try:
        workers_module = importlib.import_module("workers")
    except ImportError:
        return await asyncio.to_thread(
            _post_webhook_stdlib, url, body.encode("utf-8"), headers
        )
    fetch: Any = workers_module.fetch
    response = await fetch(  # pragma: no cover
        url, method="POST", headers=headers, body=body
    )
    return int(response.status)  # pragma: no cover


class WebhookService:
    """Enqueue lifecycle events and deliver queued webhook rows."""

    def __init__(
        self, webhooks: WebhookRepository, urls: Sequence[str] = ()
    ) -> None:
        self._webhooks = webhooks
        self._urls = tuple(urls)

    async def emit(
        self, event_type: str, data: Mapping[str, Any]
    ) -> str | None:
        """Persist one delivery per configured URL; return the event id.

        Enqueue failures are logged and swallowed: a broken outbox
        insert must not fail the account operation that already
        committed, and the failure stays visible in the logs.
        """
        if not self._urls:
            return None

        event_id = str(uuid.uuid4())
        now = to_iso(utc_now())
        payload = json.dumps(
            {
                "id": event_id,
                "type": event_type,
                "created_at": now,
                "data": dict(data),
            },
            sort_keys=True,
            separators=(",", ":"),
        )
        for url in self._urls:
            try:
                await self._webhooks.enqueue(
                    delivery_id=str(uuid.uuid4()),
                    event_id=event_id,
                    event_type=event_type,
                    url=url,
                    payload=payload,
                    now=now,
                )
            except Exception as exc:
                log_event(
                    logger,
                    "webhook.enqueue_failed",
                    level=logging.ERROR,
                    fields={
                        "event_id": event_id,
                        "event_type": event_type,
                        "error_type": type(exc).__name__,
                    },
                )
        return event_id

    async def deliver_due(
        self,
        env: Any,
        *,
        now_dt: datetime | None = None,
        limit: int = DELIVERY_BATCH_SIZE,
    ) -> int:
        """Attempt every due delivery once; return the delivered count."""
        current = now_dt or utc_now()
        now = to_iso(current)
        try:
            signing = key_set(env).signing
        except Exception as exc:
            log_event(
                logger,
                "webhook.delivery_failed",
                level=logging.ERROR,
                fields={
                    "reason": "signing_key_unavailable",
                    "error_type": type(exc).__name__,
                },
            )
            return 0

        rows = await self._webhooks.find_due(now=now, limit=limit)
        delivered = 0
        if rows:
            semaphore = asyncio.Semaphore(DELIVERY_CONCURRENCY)

            async def attempt_one(row: Mapping[str, Any]) -> bool:
                async with semaphore:
                    return await self._attempt(
                        row, signing=signing, now_dt=current, now=now
                    )

            results = await asyncio.gather(*(attempt_one(r) for r in rows))
            delivered = sum(1 for success in results if success)

        cutoff = to_iso(add_seconds(current, -RETENTION_DAYS * 24 * 60 * 60))
        try:
            await self._webhooks.purge_delivered(before=cutoff)
        except Exception as exc:
            log_event(
                logger,
                "webhook.purge_failed",
                level=logging.WARNING,
                fields={"error_type": type(exc).__name__},
            )

        return delivered

    async def _attempt(
        self,
        row: Mapping[str, Any],
        *,
        signing: SigningKey,
        now_dt: datetime,
        now: str,
    ) -> bool:
        """Sign and POST one delivery, recording the outcome."""
        delivery_id = str(row["id"])
        event_id = str(row["event_id"])
        event_type = str(row["event_type"])
        body = str(row["payload"])
        attempts = int(row["attempts"]) + 1
        timestamp = int(now_dt.timestamp())
        signature = base64.b64encode(
            signing.private_key.sign(f"{timestamp}.{body}".encode())
        ).decode("ascii")
        headers = {
            "Content-Type": "application/json",
            SIGNATURE_HEADER: (
                f"t={timestamp},kid={signing.kid},v1={signature}"
            ),
            "Auth-Webhook-Id": event_id,
            "Auth-Webhook-Type": event_type,
        }

        error_type: str | None = None
        try:
            status = await _deliver_http(str(row["url"]), body, headers)
            if 200 <= status < 300:
                await self._webhooks.mark_delivered(delivery_id, now=now)
                log_event(
                    logger,
                    "webhook.delivered",
                    fields={
                        "event_id": event_id,
                        "event_type": event_type,
                        "delivery_id": delivery_id,
                        "attempts": attempts,
                    },
                )
                return True
            error_type = f"http_{status}"
            error = error_type
        except Exception as exc:
            error_type = type(exc).__name__
            error = f"{error_type}: {exc}"[:300]

        if attempts >= MAX_ATTEMPTS:
            await self._webhooks.mark_dead(
                delivery_id, attempts=attempts, error=error, now=now
            )
            log_event(
                logger,
                "webhook.delivery_dead",
                level=logging.ERROR,
                fields={
                    "event_id": event_id,
                    "event_type": event_type,
                    "delivery_id": delivery_id,
                    "attempts": attempts,
                    "error_type": error_type or "",
                },
            )
            return False

        delay = min(
            BASE_DELAY_SECONDS * (2 ** (attempts - 1)), MAX_DELAY_SECONDS
        )
        next_attempt_at = to_iso(add_seconds(now_dt, delay))
        await self._webhooks.reschedule(
            delivery_id,
            attempts=attempts,
            next_attempt_at=next_attempt_at,
            error=error,
            now=now,
        )
        log_event(
            logger,
            "webhook.delivery_failed",
            level=logging.WARNING,
            fields={
                "event_id": event_id,
                "event_type": event_type,
                "delivery_id": delivery_id,
                "attempts": attempts,
                "next_attempt_at": next_attempt_at,
                "error_type": error_type or "",
            },
        )
        return False
