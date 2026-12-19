"""Build a public JWKS document from the configured verification keys.

The document never includes the private signing key.
Each entry contains the raw Ed25519 public key and verification metadata.
"""

from __future__ import annotations

from typing import Any

from auth_thavarshan_com.security.tokens.constants import ALGORITHM
from auth_thavarshan_com.security.tokens.encoding import b64url
from auth_thavarshan_com.security.tokens.keys import key_set, public_raw


def build_jwks(env: Any) -> dict[str, Any]:
    """Return all configured public keys in deterministic key-ID order."""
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
