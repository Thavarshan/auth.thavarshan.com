"""JWT signing, verification, and JWKS tests."""

from __future__ import annotations

import base64
import json
import time
from types import SimpleNamespace
from typing import Any

import httpx
import jwt
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from auth_thavarshan_com.contracts.errors import TokenError
from auth_thavarshan_com.security import tokens


def _payload(env: Any, **overrides: Any) -> dict[str, Any]:
    now = int(time.time())
    payload: dict[str, Any] = {
        "sub": "user-123",
        "iss": env.AUTH_ISSUER,
        "aud": env.AUTH_AUDIENCE,
        "iat": now,
        "exp": now + 900,
        "jti": "token-id",
    }
    payload.update(overrides)
    return payload


def _sign(
    env: Any,
    payload: dict[str, Any],
    private_key: Any = None,
    kid: str | None = None,
) -> str:
    keys = tokens.key_set(env)
    key = private_key or keys.signing.private_key
    header_kid = kid or keys.signing.kid
    return jwt.encode(
        payload, key, algorithm="EdDSA", headers={"kid": header_kid}
    )


async def test_access_token_round_trip(env: Any) -> None:
    """Issued access tokens verify and carry only required claims."""
    token, expires_in = tokens.sign_access_token(env, "user-123")
    assert expires_in == 900
    payload = tokens.verify_access_token(env, token)
    assert payload["sub"] == "user-123"
    assert payload["iss"] == env.AUTH_ISSUER
    assert payload["aud"] == env.AUTH_AUDIENCE
    assert set(payload) == {
        "sub",
        "iss",
        "aud",
        "iat",
        "exp",
        "jti",
        "ver",
        "roles",
    }
    assert payload["roles"] == []


async def test_legacy_access_token_without_roles_claim_is_accepted(
    env: Any,
) -> None:
    """Tokens issued before roles existed remain verifiable."""
    payload = tokens.verify_access_token(env, _sign(env, _payload(env)))
    assert payload["sub"] == "user-123"
    assert "roles" not in payload


async def test_verification_does_not_require_database(env: Any) -> None:
    """JWT verification works with no database binding at all."""
    token, _ = tokens.sign_access_token(env, "user-123")
    stateless = SimpleNamespace(
        JWT_PRIVATE_KEY=env.JWT_PRIVATE_KEY,
        AUTH_ISSUER=env.AUTH_ISSUER,
        AUTH_AUDIENCE=env.AUTH_AUDIENCE,
    )
    payload = tokens.verify_access_token(stateless, token)
    assert payload["sub"] == "user-123"


async def test_rejects_wrong_signature(env: Any) -> None:
    """Tokens signed by an unrelated key are rejected."""
    other = Ed25519PrivateKey.generate()
    token = _sign(env, _payload(env), private_key=other)
    with pytest.raises(TokenError):
        tokens.verify_access_token(env, token)


async def test_rejects_expired_token(env: Any) -> None:
    """Expired tokens are rejected."""
    now = int(time.time())
    token = _sign(env, _payload(env, iat=now - 1000, exp=now - 10))
    with pytest.raises(TokenError):
        tokens.verify_access_token(env, token)


async def test_rejects_future_issued_at(env: Any) -> None:
    """Tokens issued in the future are rejected."""
    now = int(time.time())
    token = _sign(env, _payload(env, iat=now + 600, exp=now + 1200))
    with pytest.raises(TokenError):
        tokens.verify_access_token(env, token)


async def test_rejects_wrong_issuer(env: Any) -> None:
    """Tokens with the wrong issuer are rejected."""
    token = _sign(env, _payload(env, iss="https://evil.example"))
    with pytest.raises(TokenError):
        tokens.verify_access_token(env, token)


async def test_rejects_wrong_audience(env: Any) -> None:
    """Tokens with the wrong audience are rejected."""
    token = _sign(env, _payload(env, aud="other-service"))
    with pytest.raises(TokenError):
        tokens.verify_access_token(env, token)


async def test_rejects_unknown_key_id(env: Any) -> None:
    """Tokens signed with an unknown kid are rejected."""
    token = _sign(env, _payload(env), kid="unknown-kid")
    with pytest.raises(TokenError):
        tokens.verify_access_token(env, token)


async def test_rejects_missing_key_id(env: Any) -> None:
    """Tokens without a kid are rejected."""
    keys = tokens.key_set(env)
    token = jwt.encode(
        _payload(env), keys.signing.private_key, algorithm="EdDSA"
    )
    with pytest.raises(TokenError):
        tokens.verify_access_token(env, token)


async def test_rejects_unsigned_algorithm(env: Any) -> None:
    """The 'none' algorithm is never accepted."""
    keys = tokens.key_set(env)
    token = jwt.encode(
        _payload(env),
        "",
        algorithm="none",
        headers={"kid": keys.signing.kid},
    )
    with pytest.raises(TokenError):
        tokens.verify_access_token(env, token)


async def test_jwks_exposes_public_key(
    client: httpx.AsyncClient, env: Any
) -> None:
    """The JWKS endpoint publishes the active Ed25519 public key."""
    response = await client.get("/.well-known/jwks.json")
    assert response.status_code == 200
    body = response.json()
    assert len(body["keys"]) == 1
    key = body["keys"][0]
    assert key["kty"] == "OKP"
    assert key["crv"] == "Ed25519"
    assert key["use"] == "sig"
    assert key["alg"] == "EdDSA"
    assert key["kid"] == tokens.key_set(env).signing.kid
    public = tokens.key_set(env).signing.public_key
    expected = public.public_bytes(
        serialization.Encoding.Raw, serialization.PublicFormat.Raw
    )
    assert key["x"] == base64.urlsafe_b64encode(expected).rstrip(b"=").decode()
    assert response.headers["cache-control"] == "public, max-age=300"


async def test_key_rotation_accepts_old_tokens(env: Any) -> None:
    """A rotated key set still verifies tokens from the previous key."""
    original = tokens.key_set(env)
    old_private = original.signing.private_key
    old_kid = original.signing.kid
    old_public = original.signing.public_key.public_bytes(
        serialization.Encoding.Raw, serialization.PublicFormat.Raw
    )
    new_key = Ed25519PrivateKey.generate()
    new_kid = "rotated-key"
    env.JWT_PRIVATE_KEY = base64.b64encode(
        new_key.private_bytes(
            serialization.Encoding.Raw,
            serialization.PrivateFormat.Raw,
            serialization.NoEncryption(),
        )
    ).decode()
    env.JWT_ACTIVE_KID = new_kid
    env.JWT_ADDITIONAL_PUBLIC_KEYS = json.dumps(
        {old_kid: base64.b64encode(old_public).decode()}
    )
    old_token = _sign(env, _payload(env), private_key=old_private, kid=old_kid)
    payload = tokens.verify_access_token(env, old_token)
    assert payload["sub"] == "user-123"
    jwks = tokens.build_jwks(env)
    assert {key["kid"] for key in jwks["keys"]} == {old_kid, new_kid}


async def test_pem_private_key_is_supported(env: Any) -> None:
    """PEM PKCS#8 private keys work as Worker secrets."""
    keys = tokens.key_set(env)
    pem = keys.signing.private_key.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    ).decode()
    pem_env = SimpleNamespace(
        JWT_PRIVATE_KEY=pem,
        AUTH_ISSUER=env.AUTH_ISSUER,
        AUTH_AUDIENCE=env.AUTH_AUDIENCE,
    )
    token, _ = tokens.sign_access_token(pem_env, "user-1")
    assert tokens.verify_access_token(pem_env, token)["sub"] == "user-1"


async def test_pem_public_key_is_supported(env: Any) -> None:
    """PEM public keys can be added for key rotation."""
    keys = tokens.key_set(env)
    public_pem = keys.signing.public_key.public_bytes(
        serialization.Encoding.PEM,
        serialization.PublicFormat.SubjectPublicKeyInfo,
    ).decode()
    pem_env = SimpleNamespace(
        JWT_PRIVATE_KEY=env.JWT_PRIVATE_KEY,
        AUTH_ISSUER=env.AUTH_ISSUER,
        AUTH_AUDIENCE=env.AUTH_AUDIENCE,
        JWT_ADDITIONAL_PUBLIC_KEYS=json.dumps({"extra": public_pem}),
    )
    jwks = tokens.build_jwks(pem_env)
    assert {key["kid"] for key in jwks["keys"]} == {
        keys.signing.kid,
        "extra",
    }


def test_invalid_key_material_is_rejected() -> None:
    """Non-Ed25519 and malformed key material is rejected."""
    from cryptography.hazmat.primitives.asymmetric import rsa

    with pytest.raises(ValueError):
        tokens.load_private_key("AAAA")
    with pytest.raises(ValueError):
        tokens.load_public_key("AAAA")
    rsa_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    rsa_private = rsa_key.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    ).decode()
    with pytest.raises(ValueError):
        tokens.load_private_key(rsa_private)
    rsa_public = (
        rsa_key.public_key()
        .public_bytes(
            serialization.Encoding.PEM,
            serialization.PublicFormat.SubjectPublicKeyInfo,
        )
        .decode()
    )
    with pytest.raises(ValueError):
        tokens.load_public_key(rsa_public)


def test_missing_private_key_is_rejected() -> None:
    """A missing signing key is a configuration error."""
    with pytest.raises(RuntimeError):
        tokens.build_key_set("", None, None)


def test_invalid_additional_key_configuration(env: Any) -> None:
    """Malformed rotation key configuration is rejected."""
    with pytest.raises(ValueError):
        tokens.build_key_set(env.JWT_PRIVATE_KEY, None, "[]")
    with pytest.raises(ValueError):
        tokens.build_key_set(env.JWT_PRIVATE_KEY, None, json.dumps({"kid": 5}))
    with pytest.raises(ValueError):
        tokens.build_key_set(
            env.JWT_PRIVATE_KEY, None, json.dumps({"kid": "AAAA"})
        )


async def test_rejects_empty_subject(env: Any) -> None:
    """Tokens with an empty subject are rejected."""
    token = _sign(env, _payload(env, sub=""))
    with pytest.raises(TokenError):
        tokens.verify_access_token(env, token)
