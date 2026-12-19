"""EdDSA access-token signing and local claim verification.

Tokens are short-lived JWTs. Verification selects a configured public key by
``kid`` and validates the signature, issuer, audience, and required claims.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any, cast

import jwt

from auth_thavarshan_com.contracts.errors.token_error import TokenError
from auth_thavarshan_com.security.tokens.constants import (
    ACCESS_TOKEN_SECONDS,
    ACCESS_TOKEN_TTL,
    ALGORITHM,
)
from auth_thavarshan_com.security.tokens.keys import audience, issuer, key_set

if TYPE_CHECKING:
    from collections.abc import Sequence


def sign_access_token(
    env: Any,
    user_id: str,
    token_version: int = 0,
    roles: Sequence[str] = (),
) -> tuple[str, int]:
    """Sign a token for ``user_id`` and return its lifetime in seconds.

    The ``roles`` claim is a snapshot of the user's assigned roles, and the
    ``ver`` claim carries the user's token version at issuance;
    tokens without it (issued before versioning) read as version 0.
    """
    keys = key_set(env)
    now = datetime.now(UTC)
    expires = now + ACCESS_TOKEN_TTL
    payload: dict[str, Any] = {
        "sub": user_id,
        "iss": issuer(env),
        "aud": audience(env),
        "iat": int(now.timestamp()),
        "exp": int(expires.timestamp()),
        "jti": str(uuid.uuid4()),
        "ver": token_version,
        "roles": list(roles),
    }
    token = jwt.encode(
        payload,
        keys.signing.private_key,
        algorithm=ALGORITHM,
        headers={"kid": keys.signing.kid},
    )

    return token, ACCESS_TOKEN_SECONDS


def verify_access_token(env: Any, token: str) -> dict[str, Any]:
    """Verify a token and return its claims without querying the database.

    Tokens with missing or unknown key identifiers, invalid signatures, or
    invalid required claims raise ``TokenError``.
    """
    try:
        header = jwt.get_unverified_header(token)
        kid = header.get("kid")
        if not isinstance(kid, str) or not kid:
            raise TokenError("Token is missing a key identifier")
        keys = key_set(env)
        public_key = keys.public_keys.get(kid)
        if public_key is None:
            raise TokenError("Token was signed with an unknown key")
        payload = jwt.decode(
            token,
            public_key,
            algorithms=[ALGORITHM],
            issuer=issuer(env),
            audience=audience(env),
            options={
                "require": ["sub", "iss", "aud", "iat", "exp", "jti"],
                "verify_signature": True,
            },
        )
    except (jwt.PyJWTError, ValueError, TypeError) as exc:
        raise TokenError("Access token is invalid") from exc

    subject = payload.get("sub")
    if not isinstance(subject, str) or not subject:
        raise TokenError("Access token subject is invalid")
    roles = payload.get("roles", [])
    role_values = cast("list[Any]", roles) if isinstance(roles, list) else []
    if not isinstance(roles, list) or not all(
        isinstance(role, str) for role in role_values
    ):
        raise TokenError("Access token roles are invalid")
    return payload
