"""Fixed-window rate limiting and login lockout.

Counters live in D1. One atomic upsert increments each counter.
This enforces limits across workers and concurrent requests.
Every attempt counts, whether it succeeds or fails.
Per-IP and per-email limits help prevent credential stuffing and CPU exhaustion.
Repeated credential failures also lock the account temporarily.
A successful login clears the lockout.

All limits are configurable via environment variables; invalid or
non-positive values fall back to the defaults.
"""

from __future__ import annotations

import hashlib
import logging
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any

from auth_thavarshan_com.core.environment import env_value
from auth_thavarshan_com.core.observability import (
    email_fingerprint,
    log_event,
)
from auth_thavarshan_com.core.time import to_iso, utc_now

if TYPE_CHECKING:
    from auth_thavarshan_com.contracts.protocols.rate_limit_repository import (
        RateLimitRepository,
    )

logger = logging.getLogger(__name__)


def _config_int(env: Any, name: str, default: int) -> int:
    """Read a positive-int env override, falling back to ``default``."""
    raw = env_value(env, name)
    if raw is None:
        return default
    try:
        value = int(raw)
    except ValueError:
        return default
    return value if value > 0 else default


def _dimension_hash(value: str) -> str:
    """Hash a rate-limit dimension (IP or email) for use in a key."""
    return hashlib.sha256(value.strip().lower().encode("utf-8")).hexdigest()


def _window_start(epoch: int, window_seconds: int) -> tuple[str, int]:
    """Return (ISO window start, Retry-After seconds) for a window."""
    start = (epoch // window_seconds) * window_seconds
    retry_after = start + window_seconds - epoch
    return to_iso(datetime.fromtimestamp(start, UTC)), retry_after


class RateLimitService:
    """Enforce per-IP/per-email attempt limits and login lockout."""

    def __init__(self, limits: RateLimitRepository, env: Any) -> None:
        """Set the rate-limit repository and Worker time windows."""
        self._limits = limits
        self._window_seconds = _config_int(env, "RATE_LIMIT_WINDOW_SECONDS", 60)
        self._login_ip_max = _config_int(env, "RATE_LIMIT_LOGIN_IP_MAX", 10)
        self._login_email_max = _config_int(
            env, "RATE_LIMIT_LOGIN_EMAIL_MAX", 5
        )
        self._register_ip_max = _config_int(
            env, "RATE_LIMIT_REGISTER_IP_MAX", 5
        )
        self._register_email_max = _config_int(
            env, "RATE_LIMIT_REGISTER_EMAIL_MAX", 5
        )
        self._refresh_ip_max = _config_int(env, "RATE_LIMIT_REFRESH_IP_MAX", 30)
        self._verify_ip_max = _config_int(env, "RATE_LIMIT_VERIFY_IP_MAX", 10)
        self._invitation_ip_max = _config_int(
            env, "RATE_LIMIT_INVITATION_IP_MAX", 10
        )
        self._introspect_ip_max = _config_int(
            env, "RATE_LIMIT_INTROSPECT_IP_MAX", 60
        )
        self._lockout_threshold = _config_int(
            env, "RATE_LIMIT_LOGIN_LOCKOUT_THRESHOLD", 10
        )
        self._lockout_window_seconds = _config_int(
            env, "RATE_LIMIT_LOGIN_LOCKOUT_WINDOW_SECONDS", 900
        )

    async def check_login(
        self, ip: str, email: str, *, now_dt: datetime | None = None
    ) -> int | None:
        """Count a login attempt; return Retry-After if limited."""
        current = now_dt or utc_now()
        retry_after = await self._lockout_retry_after(email, current)
        if retry_after is not None:
            return retry_after
        retry_after = await self._hit(
            f"login:ip:{_dimension_hash(ip)}",
            self._login_ip_max,
            route="login",
            dimension="ip",
            now_dt=current,
        )
        if retry_after is not None:
            return retry_after
        return await self._hit(
            f"login:email:{email_fingerprint(email)}",
            self._login_email_max,
            route="login",
            dimension="email",
            now_dt=current,
        )

    async def record_login_failure(
        self, email: str, *, now_dt: datetime | None = None
    ) -> None:
        """Count one credential failure toward the account lockout."""
        await self._increment(
            f"login_fail:email:{email_fingerprint(email)}",
            self._lockout_window_seconds,
            now_dt or utc_now(),
        )

    async def record_login_success(self, email: str) -> None:
        """Clear the account's failure counter after a good login."""
        await self._limits.reset(f"login_fail:email:{email_fingerprint(email)}")

    async def check_register(
        self, ip: str, email: str, *, now_dt: datetime | None = None
    ) -> int | None:
        """Count a registration attempt; return Retry-After if limited."""
        current = now_dt or utc_now()
        retry_after = await self._hit(
            f"register:ip:{_dimension_hash(ip)}",
            self._register_ip_max,
            route="register",
            dimension="ip",
            now_dt=current,
        )
        if retry_after is not None:
            return retry_after
        return await self._hit(
            f"register:email:{email_fingerprint(email)}",
            self._register_email_max,
            route="register",
            dimension="email",
            now_dt=current,
        )

    async def check_refresh(
        self, ip: str, *, now_dt: datetime | None = None
    ) -> int | None:
        """Count a refresh attempt; return Retry-After if limited."""
        return await self._hit(
            f"refresh:ip:{_dimension_hash(ip)}",
            self._refresh_ip_max,
            route="refresh",
            dimension="ip",
            now_dt=now_dt or utc_now(),
        )

    async def check_introspect(
        self, ip: str, *, now_dt: datetime | None = None
    ) -> int | None:
        """Count an introspection attempt; return Retry-After if limited."""
        return await self._hit(
            f"introspect:ip:{_dimension_hash(ip)}",
            self._introspect_ip_max,
            route="introspect",
            dimension="ip",
            now_dt=now_dt or utc_now(),
        )

    async def check_verify_email(
        self, ip: str, *, now_dt: datetime | None = None
    ) -> int | None:
        """Count a verification attempt; return Retry-After if limited."""
        return await self._hit(
            f"verify:ip:{_dimension_hash(ip)}",
            self._verify_ip_max,
            route="verify-email",
            dimension="ip",
            now_dt=now_dt or utc_now(),
        )

    async def check_invitation(
        self, ip: str, *, now_dt: datetime | None = None
    ) -> int | None:
        """Count invitation and password-setup attempts; return Retry-After."""
        return await self._hit(
            f"invitation:ip:{_dimension_hash(ip)}",
            self._invitation_ip_max,
            route="invitation",
            dimension="ip",
            now_dt=now_dt or utc_now(),
        )

    async def _increment(
        self, key: str, window_seconds: int, now_dt: datetime
    ) -> int:
        """Atomically increment ``key`` in its current window."""
        window_start, _retry = _window_start(
            int(now_dt.timestamp()), window_seconds
        )
        return await self._limits.increment(
            key, window_start=window_start, now=to_iso(now_dt)
        )

    async def _hit(
        self,
        key: str,
        max_attempts: int,
        *,
        route: str,
        dimension: str,
        now_dt: datetime,
    ) -> int | None:
        """Increment a counter; return Retry-After when over the limit."""
        _window_start_iso, retry_after = _window_start(
            int(now_dt.timestamp()), self._window_seconds
        )
        count = await self._increment(key, self._window_seconds, now_dt)
        if count <= max_attempts:
            return None
        log_event(
            logger,
            "auth.rate_limited",
            level=logging.WARNING,
            fields={
                "route": route,
                "dimension": dimension,
                "retry_after": retry_after,
            },
        )
        return retry_after

    async def _lockout_retry_after(
        self, email: str, now_dt: datetime
    ) -> int | None:
        """Return Retry-After while the account is failure-locked."""
        key = f"login_fail:email:{email_fingerprint(email)}"
        row = await self._limits.get(key)
        if row is None:
            return None
        window_start, retry_after = _window_start(
            int(now_dt.timestamp()), self._lockout_window_seconds
        )
        if str(row["window_start"]) != window_start:
            return None
        if int(row["count"]) < self._lockout_threshold:
            return None
        log_event(
            logger,
            "auth.rate_limited",
            level=logging.WARNING,
            fields={
                "route": "login",
                "dimension": "lockout",
                "retry_after": retry_after,
            },
        )
        return retry_after
