"""HTTP kernel and service container tests."""

from __future__ import annotations

import logging
from typing import Any

import httpx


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
