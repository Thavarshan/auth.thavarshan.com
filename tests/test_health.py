"""Health (liveness) and readiness endpoint tests."""

from __future__ import annotations

from typing import Any

import httpx


class _BrokenDatabase:
    """Stand-in D1 binding whose queries always fail."""

    def prepare(self, _query: str) -> Any:
        raise RuntimeError("d1 unreachable")


class _EmptyStatement:
    async def first(self) -> Any:
        return None


class _EmptyDatabase:
    """Stand-in D1 binding that returns no rows."""

    def prepare(self, _query: str) -> Any:
        return _EmptyStatement()


async def test_health_returns_ok(client: httpx.AsyncClient) -> None:
    """The health endpoint responds without touching state."""
    response = await client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


async def test_ready_returns_ok_in_development(
    client: httpx.AsyncClient,
) -> None:
    """Readiness passes with a reachable database outside production."""
    response = await client.get("/ready")
    assert response.status_code == 200, response.text
    assert response.json() == {
        "status": "ready",
        "checks": {
            "database": "ok",
            "email": "ok",
            "password_hasher": "ok",
        },
    }


async def test_ready_returns_503_when_database_is_unreachable(
    client: httpx.AsyncClient, env: Any
) -> None:
    """A failing D1 query makes readiness fail with per-check detail."""
    env.DB = _BrokenDatabase()
    response = await client.get("/ready")
    assert response.status_code == 503, response.text
    assert response.json() == {
        "status": "not_ready",
        "checks": {
            "database": "error",
            "email": "ok",
            "password_hasher": "ok",
        },
    }


async def test_ready_returns_503_in_production_without_email_config(
    client: httpx.AsyncClient, env: Any
) -> None:
    """Production readiness requires email delivery to be configured."""
    env.ENVIRONMENT = "production"
    response = await client.get("/ready")
    assert response.status_code == 503, response.text
    assert response.json() == {
        "status": "not_ready",
        "checks": {
            "database": "ok",
            "email": "error",
            "password_hasher": "ok",
        },
    }


async def test_ready_returns_ok_in_production_with_email_config(
    client: httpx.AsyncClient, env: Any
) -> None:
    """Production readiness passes once email credentials are present."""
    env.ENVIRONMENT = "production"
    env.RESEND_API_KEY = "re_test"
    env.EMAIL_FROM = "verify@example.com"
    response = await client.get("/ready")
    assert response.status_code == 200, response.text
    assert response.json()["status"] == "ready"


async def test_ready_returns_503_when_database_binding_missing(
    client: httpx.AsyncClient, env: Any
) -> None:
    """A missing DB binding makes the readiness probe fail."""
    env.DB = None
    response = await client.get("/ready")
    assert response.status_code == 503, response.text
    assert response.json()["checks"]["database"] == "error"


async def test_ready_returns_503_when_database_query_returns_no_row(
    client: httpx.AsyncClient, env: Any
) -> None:
    """An empty readiness query result makes the probe fail."""
    env.DB = _EmptyDatabase()
    response = await client.get("/ready")
    assert response.status_code == 503, response.text
    assert response.json()["checks"]["database"] == "error"
