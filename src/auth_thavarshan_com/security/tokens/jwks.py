"""JSON Web Key Set construction."""

from __future__ import annotations

from typing import Any

from auth_thavarshan_com.security.tokens.constants import ALGORITHM
from auth_thavarshan_com.security.tokens.encoding import b64url
from auth_thavarshan_com.security.tokens.keys import key_set, public_raw


def build_jwks(env: Any) -> dict[str, Any]:
    """Build the public JSON Web Key Set for the configured keys."""
    keys = key_set(env)
    jwks: list[dict[str, str]] = []
    for kid, public_key in sorted(keys.public_keys.items()):
        jwks.append(
            {
                "kty": "OKP",
                "crv": "Ed25519",
                "x": b64url(public_raw(public_key)),
                "kid": kid,
                "use": "sig",
                "alg": ALGORITHM,
            }
        )
    return {"keys": jwks}
