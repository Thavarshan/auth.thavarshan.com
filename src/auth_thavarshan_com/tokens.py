"""Ed25519 JWT signing, verification, JWKS, and opaque token helpers."""

from __future__ import annotations

import base64
import hashlib
import json
import secrets
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from functools import lru_cache
from typing import Any, cast

import jwt
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import (
    Ed25519PrivateKey,
    Ed25519PublicKey,
)

from auth_thavarshan_com.database import env_value

ALGORITHM = "EdDSA"
DEFAULT_ISSUER = "https://auth.thavarshan.com"
DEFAULT_AUDIENCE = "auth.thavarshan.com"
ACCESS_TOKEN_TTL = timedelta(minutes=15)
REFRESH_TOKEN_TTL = timedelta(days=30)
VERIFICATION_TOKEN_TTL = timedelta(hours=24)
ACCESS_TOKEN_SECONDS = int(ACCESS_TOKEN_TTL.total_seconds())
REFRESH_TOKEN_SECONDS = int(REFRESH_TOKEN_TTL.total_seconds())
VERIFICATION_TOKEN_SECONDS = int(VERIFICATION_TOKEN_TTL.total_seconds())


class TokenError(Exception):
    """Raised when an access token cannot be trusted."""


@dataclass(frozen=True)
class SigningKey:
    """The active Ed25519 signing key and its identifier."""

    kid: str
    private_key: Ed25519PrivateKey
    public_key: Ed25519PublicKey


@dataclass(frozen=True)
class KeySet:
    """The active signing key and every accepted verification key."""

    signing: SigningKey
    public_keys: dict[str, Ed25519PublicKey]


def _b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _decode_b64(value: str) -> bytes:
    padded = value + "=" * (-len(value) % 4)
    return base64.urlsafe_b64decode(padded)


def _load_private_key(encoded: str) -> Ed25519PrivateKey:
    text = encoded.strip()
    raw = (
        text.encode("utf-8")
        if text.startswith("-----BEGIN")
        else _decode_b64(text)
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


def _load_public_key(encoded: str) -> Ed25519PublicKey:
    text = encoded.strip()
    raw = (
        text.encode("utf-8")
        if text.startswith("-----BEGIN")
        else _decode_b64(text)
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


def _public_raw(public_key: Ed25519PublicKey) -> bytes:
    return public_key.public_bytes(
        serialization.Encoding.Raw,
        serialization.PublicFormat.Raw,
    )


def _derive_kid(public_key: Ed25519PublicKey) -> str:
    digest = hashlib.sha256(_public_raw(public_key)).digest()
    return _b64url(digest[:16])


def issuer(env: Any) -> str:
    """Return the configured token issuer."""
    return env_value(env, "AUTH_ISSUER", DEFAULT_ISSUER) or DEFAULT_ISSUER


def audience(env: Any) -> str:
    """Return the configured token audience."""
    return env_value(env, "AUTH_AUDIENCE", DEFAULT_AUDIENCE) or DEFAULT_AUDIENCE


@lru_cache(maxsize=8)
def _build_key_set(
    private_secret: str,
    kid_override: str | None,
    additional_public_keys: str | None,
) -> KeySet:
    if not private_secret:
        raise RuntimeError("JWT_PRIVATE_KEY is not configured")
    private_key = _load_private_key(private_secret)
    public_key = private_key.public_key()
    kid = kid_override or _derive_kid(public_key)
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
            public_keys[extra_kid] = _load_public_key(encoded)
    return KeySet(signing=signing, public_keys=public_keys)


def key_set(env: Any) -> KeySet:
    """Return the cached key set for the current environment."""
    private_secret = env_value(env, "JWT_PRIVATE_KEY", "") or ""
    kid_override = env_value(env, "JWT_ACTIVE_KID")
    additional = env_value(env, "JWT_ADDITIONAL_PUBLIC_KEYS")
    return _build_key_set(private_secret, kid_override, additional)


def sign_access_token(env: Any, user_id: str) -> tuple[str, int]:
    """Create a short-lived access token for a user."""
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
    }
    token = jwt.encode(
        payload,
        keys.signing.private_key,
        algorithm=ALGORITHM,
        headers={"kid": keys.signing.kid},
    )
    return token, ACCESS_TOKEN_SECONDS


def verify_access_token(env: Any, token: str) -> dict[str, Any]:
    """Verify an access token locally, without any database access."""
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
    return payload


def build_jwks(env: Any) -> dict[str, Any]:
    """Build the public JSON Web Key Set for the configured keys."""
    keys = key_set(env)
    jwks: list[dict[str, str]] = []
    for kid, public_key in sorted(keys.public_keys.items()):
        jwks.append(
            {
                "kty": "OKP",
                "crv": "Ed25519",
                "x": _b64url(_public_raw(public_key)),
                "kid": kid,
                "use": "sig",
                "alg": ALGORITHM,
            }
        )
    return {"keys": jwks}


def generate_refresh_token() -> str:
    """Generate a high-entropy opaque refresh token."""
    return secrets.token_urlsafe(48)


def generate_verification_token() -> str:
    """Generate a high-entropy email verification token."""
    return secrets.token_urlsafe(32)


def hash_token(token: str) -> str:
    """Hash an opaque token for storage using SHA-256."""
    return hashlib.sha256(token.encode("utf-8")).hexdigest()
