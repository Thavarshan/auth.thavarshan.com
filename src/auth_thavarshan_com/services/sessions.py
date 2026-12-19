"""Refresh-session creation, rotation, and revocation.

Return opaque refresh tokens only to clients.
Repositories receive SHA-256 hashes and store session-family metadata
for reuse detection.
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

from auth_thavarshan_com.contracts.errors.invalid_refresh_token_error import (
    InvalidRefreshTokenError,
)
from auth_thavarshan_com.contracts.errors.refresh_token_reuse_error import (
    RefreshTokenReuseError,
)
from auth_thavarshan_com.core.observability import log_event
from auth_thavarshan_com.core.time import add_seconds, to_iso, utc_now
from auth_thavarshan_com.security.tokens.constants import REFRESH_TOKEN_SECONDS
from auth_thavarshan_com.security.tokens.opaque import (
    generate_refresh_token,
    hash_token,
)

logger = logging.getLogger(__name__)

if TYPE_CHECKING:
    from collections.abc import Mapping
    from datetime import datetime
    from typing import Any

    from auth_thavarshan_com.contracts.protocols.session_repository import (
        SessionRepository,
    )
    from auth_thavarshan_com.contracts.protocols.user_repository import (
        UserRepository,
    )
    from auth_thavarshan_com.services.webhooks import WebhookService


class SessionService:
    """Manage refresh sessions for authenticated users.

    Session state is persisted through the repository, while token generation
    and hashing use the security token primitives.
    """

    def __init__(
        self,
        sessions: SessionRepository,
        webhooks: WebhookService | None = None,
        users: UserRepository | None = None,
    ) -> None:
        """Connect session storage with optional users and webhooks."""
        self._sessions = sessions
        self._webhooks = webhooks
        self._users = users

    async def start_session(
        self,
        user_id: str,
        *,
        now_dt: datetime | None = None,
    ) -> str:
        """Persist a new session and return its unpersisted opaque token."""
        current = now_dt or utc_now()
        token = generate_refresh_token()
        await self._sessions.create(
            user_id=user_id,
            family_id=None,
            token_hash=hash_token(token),
            expires_at=to_iso(add_seconds(current, REFRESH_TOKEN_SECONDS)),
            now=to_iso(current),
        )
        return token

    async def rotate_refresh_token(self, raw_token: str) -> tuple[str, str]:
        """Replace a valid token and return the user ID and new token.

        Reuse of a revoked token revokes its entire family. Expired tokens and
        tokens belonging to inactive users cannot be rotated.
        """
        session = await self._sessions.find_by_token_hash(hash_token(raw_token))

        if session is None:
            raise InvalidRefreshTokenError
        now_dt = utc_now()
        now = to_iso(now_dt)
        family_id = str(session["family_id"])
        if session["revoked_at"] is not None:
            await self._sessions.revoke_family(family_id, now)
            self._reuse_detected("revoked_token_reuse", session, family_id)
            if self._webhooks is not None:
                await self._webhooks.emit(
                    "session.revoked",
                    {
                        "user_id": str(session["user_id"]),
                        "family_id": family_id,
                        "scope": "family",
                        "reason": "revoked_token_reuse",
                    },
                )
            raise RefreshTokenReuseError
        if str(session["expires_at"]) <= now:
            raise InvalidRefreshTokenError
        if not int(session["is_active"]):
            await self._sessions.revoke_family(family_id, now)
            raise InvalidRefreshTokenError
        new_token = generate_refresh_token()
        user_id = str(session["user_id"])
        rotated = await self._sessions.rotate(
            old_session_id=str(session["id"]),
            user_id=user_id,
            family_id=family_id,
            token_hash=hash_token(new_token),
            expires_at=to_iso(add_seconds(now_dt, REFRESH_TOKEN_SECONDS)),
            now=now,
        )
        if not rotated:
            await self._sessions.revoke_family(family_id, now)
            self._reuse_detected("rotation_race", session, family_id)
            if self._webhooks is not None:
                await self._webhooks.emit(
                    "session.revoked",
                    {
                        "user_id": str(session["user_id"]),
                        "family_id": family_id,
                        "scope": "family",
                        "reason": "rotation_race",
                    },
                )
            raise RefreshTokenReuseError

        return user_id, new_token

    @staticmethod
    def _reuse_detected(
        reason: str, session: Mapping[str, Any], family_id: str
    ) -> None:
        """Emit a queryable refresh-token reuse event (never the token)."""
        log_event(
            logger,
            "auth.refresh_reuse_detected",
            level=logging.WARNING,
            fields={
                "reason": reason,
                "user_id": str(session["user_id"]),
                "family_id": family_id,
            },
        )

    async def revoke_session(self, raw_token: str) -> None:
        """Revoke the matching active session, if one exists."""
        token_hash = hash_token(raw_token)
        session = await self._sessions.find_by_token_hash(token_hash)
        await self._sessions.revoke(token_hash, to_iso(utc_now()))
        if session is not None and self._webhooks is not None:
            await self._webhooks.emit(
                "session.revoked",
                {
                    "user_id": str(session["user_id"]),
                    "family_id": str(session["family_id"]),
                    "scope": "session",
                },
            )

    async def revoke_all_sessions(self, user_id: str) -> None:
        """Revoke all refresh sessions and outstanding access tokens.

        Bumping the token version makes every previously issued
        access token fail its next check immediately, instead of
        surviving until expiry.
        """
        now = to_iso(utc_now())
        await self._sessions.revoke_all(user_id, now)
        new_version: int | None = None
        if self._users is not None:
            new_version = await self._users.bump_token_version(user_id, now)
        if self._webhooks is not None:
            payload: dict[str, Any] = {"user_id": user_id, "scope": "all"}
            if new_version is not None:
                payload["token_version"] = new_version
            await self._webhooks.emit("session.revoked", payload)
