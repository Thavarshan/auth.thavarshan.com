"""Tests for signed requests sent to Argonaut."""

from __future__ import annotations

import hashlib
import hmac
import json
from typing import Any

import httpx

from auth_thavarshan_com.api.providers import get_password_hasher
from auth_thavarshan_com.contracts.errors import PasswordHasherUnavailableError
from auth_thavarshan_com.main import app
from auth_thavarshan_com.services import password_hasher


class FakeResponse:
    """Represent a Worker fetch response."""

    status = 200

    async def text(self) -> str:
        """Return a JSON response body."""
        return (
            '{"hash":"$argon2id$v=19$m=19456,t=2,p=1$salt$digest",'
            '"valid":false}'
        )


class FakeWorkers:
    """Capture the request made by the Argonaut client."""

    def __init__(self) -> None:
        """Create a request recorder."""
        self.request: tuple[str, dict[str, Any]] | None = None

    async def fetch(self, url: str, **options: Any) -> FakeResponse:
        """Record the outgoing Worker fetch and return a fake response."""
        self.request = (url, options)
        return FakeResponse()


async def test_hash_request_uses_argonaut_signature(
    monkeypatch: Any,
) -> None:
    """The signature covers the exact JSON body and endpoint path."""
    workers = FakeWorkers()

    def fake_import(_name: str) -> FakeWorkers:
        return workers

    monkeypatch.setattr(
        password_hasher.importlib,
        "import_module",
        fake_import,
    )
    monkeypatch.setattr(password_hasher.time, "time", lambda: 1_800_000_000)

    secret = "a-secret-with-more-than-32-bytes"
    client = password_hasher.ArgonautPasswordHasher(
        "https://argonaut.example.test/", secret
    )
    result = await client.hash_password("sëcret")

    assert result.startswith("$argon2id$")
    assert workers.request is not None
    url, options = workers.request
    assert url == "https://argonaut.example.test/v1/hash"
    body = options["body"].encode("utf-8")
    assert json.loads(body) == {"password": "sëcret"}
    body_hash = hashlib.sha256(body).hexdigest()
    canonical = f"v1\n1800000000\nPOST\n/v1/hash\n{body_hash}".encode()
    expected = hmac.new(
        secret.encode("utf-8"), canonical, hashlib.sha256
    ).hexdigest()
    assert options["headers"]["X-Argonaut-Timestamp"] == "1800000000"
    assert options["headers"]["X-Argonaut-Signature"] == expected


async def test_unknown_account_verify_sends_null_hash(
    monkeypatch: Any,
) -> None:
    """Unknown-account verification uses Argonaut's timing-safe null hash."""
    workers = FakeWorkers()

    def fake_import(_name: str) -> FakeWorkers:
        return workers

    monkeypatch.setattr(
        password_hasher.importlib,
        "import_module",
        fake_import,
    )
    client = password_hasher.ArgonautPasswordHasher(
        "https://argonaut.example.test", "test-secret"
    )

    assert await client.verify_password("password", None) is False
    assert workers.request is not None
    _, options = workers.request
    assert json.loads(options["body"]) == {
        "password": "password",
        "hash": None,
    }


async def test_missing_secret_fails_closed() -> None:
    """Missing HMAC credentials never trigger local password hashing."""
    client = password_hasher.ArgonautPasswordHasher(
        "https://argonaut.example.test", None
    )
    assert not await client.check_health()
    try:
        await client.hash_password("password")
    except PasswordHasherUnavailableError:
        pass
    else:
        raise AssertionError("hashing unexpectedly succeeded without a secret")


async def test_registration_returns_unavailable_when_argonaut_is_unconfigured(
    client: httpx.AsyncClient,
    user_payload: dict[str, Any],
    monkeypatch: Any,
) -> None:
    """Hasher configuration failures use the public 503 error contract."""

    def unconfigured_hasher() -> password_hasher.ArgonautPasswordHasher:
        return password_hasher.ArgonautPasswordHasher(
            "https://argonaut.example.test", None
        )

    monkeypatch.setitem(
        app.dependency_overrides,
        get_password_hasher,
        unconfigured_hasher,
    )
    response = await client.post("/v1/register", json=user_payload)
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "password_service_unavailable"
