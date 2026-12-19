"""Response model for access-token introspection."""

from __future__ import annotations

from pydantic import BaseModel


class IntrospectResponse(BaseModel):
    """Definitive validity answer for an access token.

    ``active`` is false for expired, badly signed, revoked (token
    version mismatch), deactivated, or deleted-user tokens. Identity
    fields are populated only when the token is active; no profile
    data beyond the username is exposed.
    """

    active: bool
    sub: str | None = None
    username: str | None = None
    ver: int | None = None
    exp: int | None = None
