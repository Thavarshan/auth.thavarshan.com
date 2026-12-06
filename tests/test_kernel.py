"""HTTP kernel and service container tests."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Any, cast

import httpx
import pytest

from auth_thavarshan_com.api.container import ServiceContainer

if TYPE_CHECKING:
    from fastapi import Request


def test_service_container_resolves_and_rejects_unknown_services() -> None:
    """Services are resolved through registered request-aware factories."""
    container = ServiceContainer()
    sentinel = object()
    request = cast("Request", object())
    container.bind(object, lambda _: sentinel)
    assert container.resolve(object, request) is sentinel
    with pytest.raises(LookupError, match="No service registered"):
        container.resolve(float, request)


async def test_kernel_adds_request_id_and_logs_requests(
    client: httpx.AsyncClient, caplog: Any
) -> None:
    """Every response carries a request id and successful access is logged."""
    with caplog.at_level(logging.INFO, logger="auth_thavarshan_com.http"):
        response = await client.get("/health")
    assert response.status_code == 200
    assert response.headers["x-request-id"]
    messages = [record.getMessage() for record in caplog.records]
    assert "GET /health 200" in "".join(messages)
