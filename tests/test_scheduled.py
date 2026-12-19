"""Worker scheduled-handler dispatch tests."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

from auth_thavarshan_com.api import providers
from auth_thavarshan_com.main import dispatch_scheduled_event


async def test_daily_cron_dispatches_database_cleanup(
    monkeypatch: Any,
) -> None:
    """The daily cron routes to maintenance, passing its Worker env."""
    calls: list[tuple[str, Any]] = []

    async def cleanup(env: Any) -> None:
        calls.append(("cleanup", env))

    async def webhooks(env: Any) -> None:
        calls.append(("webhooks", env))

    monkeypatch.setattr(providers, "run_database_cleanup", cleanup)
    monkeypatch.setattr(providers, "run_webhook_delivery", webhooks)
    env = object()

    await dispatch_scheduled_event(SimpleNamespace(cron="0 3 * * *"), env)

    assert calls == [("cleanup", env)]


async def test_minute_cron_dispatches_webhook_delivery(
    monkeypatch: Any,
) -> None:
    """The existing per-minute cron continues delivering webhooks."""
    calls: list[tuple[str, Any]] = []

    async def cleanup(env: Any) -> None:
        calls.append(("cleanup", env))

    async def webhooks(env: Any) -> None:
        calls.append(("webhooks", env))

    monkeypatch.setattr(providers, "run_database_cleanup", cleanup)
    monkeypatch.setattr(providers, "run_webhook_delivery", webhooks)
    env = object()

    await dispatch_scheduled_event(SimpleNamespace(cron="* * * * *"), env)

    assert calls == [("webhooks", env)]


async def test_database_cleanup_skips_when_mapping_has_no_db_binding() -> None:
    """A missing D1 binding is logged and skipped instead of raising."""
    await providers.run_database_cleanup({})
