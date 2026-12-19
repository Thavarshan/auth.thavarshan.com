"""Application-level rate limiting and login lockout tests."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from typing import Any

import httpx

from auth_thavarshan_com.repositories.d1_rate_limit_repository import (
    D1RateLimitRepository,
)
from auth_thavarshan_com.services.rate_limiting import RateLimitService

WRONG = "Wr0ng-Passw0rd!2026"


def _headers(ip: str) -> dict[str, str]:
    return {"CF-Connecting-IP": ip}


def _set_limits(env: Any, **overrides: str) -> None:
    for name, value in overrides.items():
        setattr(env, name, value)


async def test_concurrent_logins_never_exceed_limit(
    client: httpx.AsyncClient,
    env: Any,
    user_payload: dict[str, Any],
    verified_user: Any,
) -> None:
    """At most the configured number of concurrent attempts proceed."""
    _set_limits(
        env,
        RATE_LIMIT_LOGIN_IP_MAX="5",
        RATE_LIMIT_LOGIN_EMAIL_MAX="100",
        RATE_LIMIT_LOGIN_LOCKOUT_THRESHOLD="1000",
    )
    await verified_user()

    async def attempt() -> int:
        response = await client.post(
            "/v1/login",
            headers=_headers("203.0.113.10"),
            json={"email": user_payload["email"], "password": WRONG},
        )
        return response.status_code

    statuses = await asyncio.gather(*(attempt() for _ in range(20)))
    assert statuses.count(401) == 5
    assert statuses.count(429) == 15


async def test_rate_limited_response_has_retry_after(
    client: httpx.AsyncClient,
    env: Any,
    user_payload: dict[str, Any],
    login_user: Any,
) -> None:
    """429 responses carry the rate_limited code and Retry-After."""
    _set_limits(env, RATE_LIMIT_LOGIN_EMAIL_MAX="1")
    await login_user(user_payload["email"], WRONG)
    response = await login_user(user_payload["email"], WRONG)
    assert response.status_code == 429, response.text
    assert response.json()["error"]["code"] == "rate_limited"
    retry_after = int(response.headers["retry-after"])
    assert 1 <= retry_after <= 60


async def test_email_limit_is_independent_of_ip(
    client: httpx.AsyncClient,
    env: Any,
    user_payload: dict[str, Any],
    verified_user: Any,
    login_user: Any,
) -> None:
    """Rotating source IPs cannot bypass the per-email limit."""
    _set_limits(
        env,
        RATE_LIMIT_LOGIN_EMAIL_MAX="2",
        RATE_LIMIT_LOGIN_IP_MAX="100",
        RATE_LIMIT_LOGIN_LOCKOUT_THRESHOLD="1000",
    )
    await verified_user()
    for index in range(2):
        response = await client.post(
            "/v1/login",
            headers=_headers(f"203.0.113.{index}"),
            json={"email": user_payload["email"], "password": WRONG},
        )
        assert response.status_code == 401, response.text
    blocked = await client.post(
        "/v1/login",
        headers=_headers("203.0.113.99"),
        json={"email": user_payload["email"], "password": WRONG},
    )
    assert blocked.status_code == 429
    # A different account from a fresh IP is unaffected.
    other = await login_user("other@example.com", WRONG)
    assert other.status_code == 401


async def test_cf_connecting_ip_is_the_client_dimension(
    client: httpx.AsyncClient,
    env: Any,
    user_payload: dict[str, Any],
    login_user: Any,
) -> None:
    """Spoofed forwarding headers cannot reset the IP counter."""
    _set_limits(
        env,
        RATE_LIMIT_LOGIN_IP_MAX="1",
        RATE_LIMIT_LOGIN_EMAIL_MAX="100",
        RATE_LIMIT_LOGIN_LOCKOUT_THRESHOLD="1000",
    )
    first = await client.post(
        "/v1/login",
        headers={
            "CF-Connecting-IP": "203.0.113.5",
            "X-Forwarded-For": "198.51.100.1",
        },
        json={"email": user_payload["email"], "password": WRONG},
    )
    assert first.status_code == 401
    second = await client.post(
        "/v1/login",
        headers={
            "CF-Connecting-IP": "203.0.113.5",
            "X-Forwarded-For": "198.51.100.2",
        },
        json={"email": "other@example.com", "password": WRONG},
    )
    assert second.status_code == 429


async def test_lockout_blocks_even_correct_password(
    env: Any,
    user_payload: dict[str, Any],
    verified_user: Any,
    login_user: Any,
) -> None:
    """Repeated failures lock the account until the window resets."""
    _set_limits(
        env,
        RATE_LIMIT_LOGIN_IP_MAX="100",
        RATE_LIMIT_LOGIN_EMAIL_MAX="100",
        RATE_LIMIT_LOGIN_LOCKOUT_THRESHOLD="3",
    )
    await verified_user()
    for _ in range(3):
        failed = await login_user(user_payload["email"], WRONG)
        assert failed.status_code == 401, failed.text
    blocked = await login_user(user_payload["email"], user_payload["password"])
    assert blocked.status_code == 429, blocked.text


async def test_successful_login_clears_failure_counter(
    env: Any,
    user_payload: dict[str, Any],
    verified_user: Any,
    login_user: Any,
) -> None:
    """A good login resets accumulated failures for the account."""
    _set_limits(
        env,
        RATE_LIMIT_LOGIN_IP_MAX="100",
        RATE_LIMIT_LOGIN_EMAIL_MAX="100",
        RATE_LIMIT_LOGIN_LOCKOUT_THRESHOLD="3",
    )
    await verified_user()
    for _ in range(2):
        assert (
            await login_user(user_payload["email"], WRONG)
        ).status_code == 401
    assert (
        await login_user(user_payload["email"], user_payload["password"])
    ).status_code == 200
    for _ in range(2):
        assert (
            await login_user(user_payload["email"], WRONG)
        ).status_code == 401
    # Only two failures since the reset: still allowed to try.
    assert (await login_user(user_payload["email"], WRONG)).status_code == 401
    # That was the third consecutive failure: now locked.
    assert (
        await login_user(user_payload["email"], user_payload["password"])
    ).status_code == 429


async def test_register_limit_per_ip(
    client: httpx.AsyncClient, env: Any, user_payload: dict[str, Any]
) -> None:
    """Registration attempts are limited per source IP."""
    _set_limits(env, RATE_LIMIT_REGISTER_IP_MAX="2")
    for index in range(2):
        payload = {**user_payload, "email": f"user{index}@example.com"}
        response = await client.post(
            "/v1/register", headers=_headers("203.0.113.7"), json=payload
        )
        assert response.status_code == 201, response.text
    blocked = await client.post(
        "/v1/register",
        headers=_headers("203.0.113.7"),
        json={**user_payload, "email": "user3@example.com"},
    )
    assert blocked.status_code == 429


async def test_refresh_limit_per_ip(
    client: httpx.AsyncClient,
    env: Any,
    user_payload: dict[str, Any],
    verified_user: Any,
    login_user: Any,
) -> None:
    """Refresh attempts are limited per source IP."""
    _set_limits(env, RATE_LIMIT_REFRESH_IP_MAX="2")
    await verified_user()
    login = await login_user(user_payload["email"], user_payload["password"])
    assert login.status_code == 200, login.text
    token = login.json()["refresh_token"]
    for _ in range(2):
        refreshed = await client.post(
            "/v1/refresh",
            headers=_headers("203.0.113.8"),
            json={"refresh_token": token},
        )
        assert refreshed.status_code == 200, refreshed.text
        token = refreshed.json()["refresh_token"]
    blocked = await client.post(
        "/v1/refresh",
        headers=_headers("203.0.113.8"),
        json={"refresh_token": token},
    )
    assert blocked.status_code == 429


async def test_verify_email_limit_per_ip(
    client: httpx.AsyncClient,
    env: Any,
    register: Any,
    outbox: list[tuple[str, str]],
) -> None:
    """Verification attempts are limited before token processing."""
    _set_limits(env, RATE_LIMIT_VERIFY_IP_MAX="1")
    assert (await register()).status_code == 201
    token = outbox[-1][1]
    first = await client.post(
        "/v1/verify-email",
        headers=_headers("203.0.113.9"),
        json={"token": token},
    )
    assert first.status_code == 200, first.text
    second = await client.post(
        "/v1/verify-email",
        headers=_headers("203.0.113.9"),
        json={"token": token},
    )
    assert second.status_code == 429


async def test_window_rollover_allows_again(env: Any) -> None:
    """Attempts are allowed again once the fixed window rolls over."""
    service = RateLimitService(
        D1RateLimitRepository(env.DB),
        SimpleNamespace(
            RATE_LIMIT_LOGIN_IP_MAX="1",
            RATE_LIMIT_LOGIN_EMAIL_MAX="100",
            RATE_LIMIT_WINDOW_SECONDS="60",
            RATE_LIMIT_LOGIN_LOCKOUT_THRESHOLD="1000",
        ),
    )
    start = datetime(2026, 1, 1, 0, 0, 30, tzinfo=UTC)
    assert (
        await service.check_login("203.0.113.1", "a@b.com", now_dt=start)
        is None
    )
    assert (
        await service.check_login("203.0.113.1", "a@b.com", now_dt=start) == 30
    )
    later = start + timedelta(seconds=31)
    assert (
        await service.check_login("203.0.113.1", "a@b.com", now_dt=later)
        is None
    )


async def test_invalid_env_limit_falls_back_to_default(env: Any) -> None:
    """A non-numeric limit env var uses the documented default (10)."""
    service = RateLimitService(
        D1RateLimitRepository(env.DB),
        SimpleNamespace(
            RATE_LIMIT_LOGIN_IP_MAX="banana",
            RATE_LIMIT_LOGIN_EMAIL_MAX="1000",
            RATE_LIMIT_LOGIN_LOCKOUT_THRESHOLD="1000",
        ),
    )
    for _ in range(10):
        assert await service.check_login("203.0.113.2", "a@b.com") is None
    assert await service.check_login("203.0.113.2", "a@b.com") is not None


async def test_atomic_increment_returns_unique_counts(env: Any) -> None:
    """Concurrent increments return each count exactly once."""
    repository = D1RateLimitRepository(env.DB)
    window = "2026-01-01T00:00:00Z"

    async def hit() -> int:
        return await repository.increment(
            "probe", window_start=window, now=window
        )

    counts = await asyncio.gather(*(hit() for _ in range(20)))
    assert sorted(counts) == list(range(1, 21))
