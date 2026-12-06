"""Ed25519 key parsing, configuration, and verification-key management.

The active private key is paired with its public key, and additional public
keys remain available so tokens signed before a rotation can still be checked.
"""

from __future__ import annotations

import hashlib
import json
from functools import lru_cache
from typing import Any, cast

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import (
    Ed25519PrivateKey,
    Ed25519PublicKey,
)

from auth_thavarshan_com.contracts.values.key_set import KeySet
from auth_thavarshan_com.contracts.values.signing_key import SigningKey
from auth_thavarshan_com.core.environment import env_value
from auth_thavarshan_com.security.tokens.constants import (
    DEFAULT_AUDIENCE,
    DEFAULT_ISSUER,
)
from auth_thavarshan_com.security.tokens.encoding import b64url, decode_b64


def load_private_key(encoded: str) -> Ed25519PrivateKey:
    """Load an Ed25519 private key from a raw seed or PEM encoding.

    Raw seeds are base64-encoded 32-byte values; any other key type or length
    raises ``ValueError``.
    """
    text = encoded.strip()
    raw = (
        text.encode("utf-8")
        if text.startswith("-----BEGIN")
        else decode_b64(text)
    )
    if raw.startswith(b"-----BEGIN"):
        key = serialization.load_pem_private_key(raw, password=None)
    elif len(raw) == 32:
        key = Ed25519PrivateKey.from_private_bytes(raw)
    else:
        raise ValueError(
            "JWT_PRIVATE_KEY must be a raw 32-byte seed or PEM key"
        )
    if not isinstance(key, Ed25519PrivateKey):
        raise ValueError("JWT_PRIVATE_KEY must be an Ed25519 private key")
    return key


def load_public_key(encoded: str) -> Ed25519PublicKey:
    """Load an Ed25519 public key from raw base64 or PEM configuration."""
    text = encoded.strip()
    raw = (
        text.encode("utf-8")
        if text.startswith("-----BEGIN")
        else decode_b64(text)
    )
    if raw.startswith(b"-----BEGIN"):
        key = serialization.load_pem_public_key(raw)
    elif len(raw) == 32:
        key = Ed25519PublicKey.from_public_bytes(raw)
    else:
        raise ValueError("Public key must be a raw 32-byte key or PEM key")
    if not isinstance(key, Ed25519PublicKey):
        raise ValueError("Public key must be an Ed25519 public key")
    return key


def public_raw(public_key: Ed25519PublicKey) -> bytes:
    """Serialize a public key to the 32-byte raw representation."""
    return public_key.public_bytes(
        serialization.Encoding.Raw,
        serialization.PublicFormat.Raw,
    )


def derive_kid(public_key: Ed25519PublicKey) -> str:
    """Derive a stable, compact identifier from the public-key digest."""
    digest = hashlib.sha256(public_raw(public_key)).digest()
    return b64url(digest[:16])


def issuer(env: Any) -> str:
    """Return the configured issuer, falling back to the service default."""
    return env_value(env, "AUTH_ISSUER", DEFAULT_ISSUER) or DEFAULT_ISSUER


def audience(env: Any) -> str:
    """Return the configured audience, falling back to the service default."""
    return env_value(env, "AUTH_AUDIENCE", DEFAULT_AUDIENCE) or DEFAULT_AUDIENCE


@lru_cache(maxsize=8)
def build_key_set(
    private_secret: str,
    kid_override: str | None,
    additional_public_keys: str | None,
) -> KeySet:
    """Load and cache the signing key and additional verification keys.

    The cache key consists only of configuration strings, allowing the same
    parsed cryptographic objects to be reused for identical environments.
    """
    if not private_secret:
        raise RuntimeError("JWT_PRIVATE_KEY is not configured")
    private_key = load_private_key(private_secret)
    public_key = private_key.public_key()
    kid = kid_override or derive_kid(public_key)
    signing = SigningKey(
        kid=kid, private_key=private_key, public_key=public_key
    )
    public_keys: dict[str, Ed25519PublicKey] = {kid: public_key}
    if additional_public_keys:
        parsed: Any = json.loads(additional_public_keys)
        if not isinstance(parsed, dict):
            raise ValueError("JWT_ADDITIONAL_PUBLIC_KEYS must be a JSON object")
        mapping = cast("dict[str, object]", parsed)
        for extra_kid, encoded in mapping.items():
            if not isinstance(encoded, str):
                raise ValueError(
                    "JWT_ADDITIONAL_PUBLIC_KEYS values must be strings"
                )
            public_keys[extra_kid] = load_public_key(encoded)

    return KeySet(signing=signing, public_keys=public_keys)


def key_set(env: Any) -> KeySet:
    """Read key-related values from ``env`` and resolve their cached key set."""
    private_secret = env_value(env, "JWT_PRIVATE_KEY", "") or ""
    kid_override = env_value(env, "JWT_ACTIVE_KID")
    additional = env_value(env, "JWT_ADDITIONAL_PUBLIC_KEYS")
    return build_key_set(private_secret, kid_override, additional)
