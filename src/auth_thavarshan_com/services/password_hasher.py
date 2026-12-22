"""Signed HTTP client for the Argonaut password-hashing service."""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import importlib
import json
import time
from typing import TYPE_CHECKING, Any, cast
from urllib.request import Request, urlopen

from auth_thavarshan_com.contracts.errors import (
    PasswordHasherUnavailableError,
)
from auth_thavarshan_com.core.environment import env_value

if TYPE_CHECKING:
    from collections.abc import Mapping


DEFAULT_ARGONAUT_URL = "https://argonaut.thavarshan.com"
REQUEST_TIMEOUT_SECONDS = 10


class ArgonautPasswordHasher:
    """Call Argonaut over TLS using its timestamped HMAC request format."""

    def __init__(self, base_url: str, secret: str | None) -> None:
        """Store the service URL and shared HMAC secret."""
        self._base_url = base_url.rstrip("/")
        self._secret = secret

    @classmethod
    def from_env(cls, env: Any) -> ArgonautPasswordHasher:
        """Build a client from Worker environment bindings."""
        return cls(
            env_value(env, "ARGONAUT_URL", DEFAULT_ARGONAUT_URL)
            or DEFAULT_ARGONAUT_URL,
            env_value(env, "ARGONAUT_HMAC_SECRET"),
        )

    async def hash_password(self, password: str) -> str:
        """Ask Argonaut to create an Argon2id PHC string."""
        result = await self._post("/v1/hash", {"password": password})
        password_hash = result.get("hash")
        if not isinstance(password_hash, str) or not password_hash.startswith(
            "$argon2id$"
        ):
            raise PasswordHasherUnavailableError
        return password_hash

    async def verify_password(
        self, password: str, password_hash: str | None
    ) -> bool:
        """Ask Argonaut to verify a hash or perform a dummy check."""
        result = await self._post(
            "/v1/verify", {"password": password, "hash": password_hash}
        )
        valid = result.get("valid")
        if not isinstance(valid, bool):
            raise PasswordHasherUnavailableError
        return valid

    async def check_health(self) -> bool:
        """Check Argonaut's unauthenticated health endpoint."""
        if not self._secret:
            return False
        try:
            response = await _request(f"{self._base_url}/healthz", method="GET")
        except Exception:
            return False
        return response[0] == 200

    async def _post(
        self, path: str, payload: Mapping[str, Any]
    ) -> dict[str, Any]:
        """Send a signed JSON request and validate its response."""
        if not self._secret:
            raise PasswordHasherUnavailableError

        body = json.dumps(
            payload, ensure_ascii=False, separators=(",", ":")
        ).encode("utf-8")
        timestamp = str(int(time.time()))
        body_hash = hashlib.sha256(body).hexdigest()
        canonical = (f"v1\n{timestamp}\nPOST\n{path}\n{body_hash}").encode()
        signature = hmac.new(
            self._secret.encode("utf-8"), canonical, hashlib.sha256
        ).hexdigest()

        try:
            status, response_body = await _request(
                f"{self._base_url}{path}",
                method="POST",
                body=body,
                headers={
                    "Content-Type": "application/json",
                    "X-Argonaut-Timestamp": timestamp,
                    "X-Argonaut-Signature": signature,
                },
            )
        except Exception as exc:
            raise PasswordHasherUnavailableError from exc
        if status != 200:
            raise PasswordHasherUnavailableError

        try:
            result: Any = json.loads(response_body)
        except (TypeError, json.JSONDecodeError) as exc:
            raise PasswordHasherUnavailableError from exc
        if not isinstance(result, dict):
            raise PasswordHasherUnavailableError
        return cast("dict[str, Any]", result)


async def _request(
    url: str,
    *,
    method: str,
    body: bytes | None = None,
    headers: dict[str, str] | None = None,
) -> tuple[int, str]:
    """Use Worker fetch in production and stdlib HTTP in local scripts."""
    try:
        workers_module = importlib.import_module("workers")
    except ImportError:
        return await asyncio.to_thread(
            _request_stdlib, url, method, body, headers
        )

    fetch: Any = workers_module.fetch
    options: dict[str, Any] = {"method": method}
    if headers:
        options["headers"] = headers
    if body is not None:
        options["body"] = body.decode("utf-8")
    response = await fetch(url, **options)
    response_text = await response.text()
    return int(response.status), str(response_text)


def _request_stdlib(
    url: str,
    method: str,
    body: bytes | None,
    headers: dict[str, str] | None,
) -> tuple[int, str]:
    """Perform a bounded HTTP request for local Python tooling."""
    request = Request(  # noqa: S310
        url, data=body, headers=headers or {}, method=method
    )
    with urlopen(request, timeout=REQUEST_TIMEOUT_SECONDS) as response:  # noqa: S310
        return int(response.status), response.read().decode("utf-8")
