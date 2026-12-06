"""Shared test fixtures and a SQLite-backed D1-compatible adapter."""

from __future__ import annotations

import base64
import sqlite3
from collections.abc import AsyncIterator, Callable, Iterator, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import httpx
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from auth_thavarshan_com.main import app
from auth_thavarshan_com.services import email_delivery

REAL_SEND_VERIFICATION_EMAIL = email_delivery.send_verification_email

DEFAULT_PASSWORD = "Str0ng-Passw0rd!2026"
MIGRATIONS = sorted(
    (Path(__file__).resolve().parents[1] / "migrations").glob("*.sql")
)


@dataclass
class LocalResult:
    """A minimal D1 result object."""

    results: list[dict[str, Any]]
    meta: dict[str, Any]


class LocalStatement:
    """A SQLite-backed stand-in for a D1 prepared statement."""

    def __init__(
        self,
        database: LocalD1,
        sql: str,
        params: Sequence[Any] = (),
    ) -> None:
        self.database = database
        self.sql = sql
        self.params = tuple(params)

    def bind(self, *params: Any) -> LocalStatement:
        return LocalStatement(self.database, self.sql, params)

    async def run(self) -> LocalResult:
        return self.database.execute(self.sql, self.params)

    async def all(self) -> LocalResult:
        return self.database.execute(self.sql, self.params)

    async def first(self, column: str | None = None) -> Any:
        result = self.database.execute(self.sql, self.params)
        if not result.results:
            return None
        row = result.results[0]
        if column is not None:
            return row[column]
        return row

    async def raw(self, columnNames: bool = False) -> list[list[Any]]:  # noqa: N803
        result = self.database.execute(self.sql, self.params)
        rows = [list(row.values()) for row in result.results]
        if columnNames and result.results:
            return [list(result.results[0].keys()), *rows]
        return rows


class LocalD1:
    """A small D1-compatible adapter backed by real SQLite."""

    def __init__(self, path: str = ":memory:") -> None:
        self.connection = sqlite3.connect(path, isolation_level=None)
        self.connection.row_factory = sqlite3.Row
        self.connection.execute("PRAGMA foreign_keys = ON")
        for migration in MIGRATIONS:
            self.connection.executescript(migration.read_text(encoding="utf-8"))

    def prepare(self, sql: str) -> LocalStatement:
        return LocalStatement(self, sql)

    def execute(self, sql: str, params: Sequence[Any]) -> LocalResult:
        cursor = self.connection.execute(sql, tuple(params))
        if cursor.description is not None:
            rows = [dict(row) for row in cursor.fetchall()]
            return LocalResult(results=rows, meta={"changes": 0})
        return LocalResult(
            results=[],
            meta={"changes": max(cursor.rowcount, 0)},
        )

    async def batch(
        self, statements: Sequence[LocalStatement]
    ) -> list[LocalResult]:
        self.connection.execute("BEGIN")
        try:
            results = [
                self.execute(statement.sql, statement.params)
                for statement in statements
            ]
            self.connection.execute("COMMIT")
            return results
        except Exception:
            self.connection.execute("ROLLBACK")
            raise

    async def exec(self, sql: str) -> dict[str, int]:
        self.connection.executescript(sql)
        return {"count": 1, "duration": 0}


class TestEnv:
    """A mutable stand-in for the Cloudflare Worker environment."""

    def __init__(self, database: LocalD1, private_key: str) -> None:
        self.DB = database
        self.JWT_PRIVATE_KEY = private_key
        self.ENVIRONMENT = "development"
        self.AUTH_ISSUER = "https://auth.thavarshan.com"
        self.AUTH_AUDIENCE = "auth.thavarshan.com"
        self.CORS_ALLOW_ORIGINS = "https://app.example.com"


class EnvMiddleware:
    """Inject the test environment into each ASGI request scope."""

    def __init__(self, application: Any, env: Any) -> None:
        self.application = application
        self.env = env

    async def __call__(
        self,
        scope: dict[str, Any],
        receive: Callable[[], Any],
        send: Callable[[Any], Any],
    ) -> None:
        if scope["type"] in {"http", "websocket"}:
            scope["env"] = self.env
        await self.application(scope, receive, send)


@pytest.fixture(scope="session")
def private_key() -> str:
    """Return a stable base64-encoded Ed25519 private seed for tests."""
    key = Ed25519PrivateKey.generate()
    raw = key.private_bytes(
        serialization.Encoding.Raw,
        serialization.PrivateFormat.Raw,
        serialization.NoEncryption(),
    )
    return base64.b64encode(raw).decode("ascii")


@pytest.fixture
def env(private_key: str) -> Iterator[TestEnv]:
    """Return a fresh environment with an isolated SQLite database."""
    database = LocalD1()
    try:
        yield TestEnv(database, private_key)
    finally:
        database.connection.close()


@pytest.fixture
async def client(env: TestEnv) -> AsyncIterator[httpx.AsyncClient]:
    """Return an HTTP client that exercises the real ASGI application."""
    transport = httpx.ASGITransport(
        app=EnvMiddleware(app, env)  # type: ignore[arg-type]
    )
    async with httpx.AsyncClient(
        transport=transport, base_url="http://testserver"
    ) as http_client:
        yield http_client


@pytest.fixture
def outbox() -> list[tuple[str, str]]:
    """Collect verification emails instead of sending them."""
    return []


@pytest.fixture(autouse=True)
def capture_email(
    monkeypatch: pytest.MonkeyPatch, outbox: list[tuple[str, str]]
) -> None:
    """Replace the email boundary with an in-memory outbox."""

    async def fake_send(env: Any, *, to_email: str, token: str) -> bool:
        outbox.append((to_email, token))
        return True

    monkeypatch.setattr(email_delivery, "send_verification_email", fake_send)


@pytest.fixture
def user_payload() -> dict[str, Any]:
    """Return a valid registration payload."""
    return {
        "first_name": "Ada",
        "last_name": "Lovelace",
        "email": "ada@example.com",
        "phone": "+14155552671",
        "password": DEFAULT_PASSWORD,
        "date_of_birth": "1990-01-02",
    }


@pytest.fixture
def register(
    client: httpx.AsyncClient,
) -> Callable[..., Any]:
    """Return a helper that registers a user."""

    async def _register(**overrides: Any) -> httpx.Response:
        payload = {
            "first_name": "Ada",
            "last_name": "Lovelace",
            "email": "ada@example.com",
            "phone": "+14155552671",
            "password": DEFAULT_PASSWORD,
            "date_of_birth": "1990-01-02",
        }
        payload.update(overrides)
        return await client.post("/v1/auth/register", json=payload)

    return _register


@pytest.fixture
def verified_user(
    client: httpx.AsyncClient,
    register: Callable[..., Any],
    outbox: list[tuple[str, str]],
) -> Callable[..., Any]:
    """Return a helper that registers and verifies a user."""

    async def _verified(**overrides: Any) -> dict[str, Any]:
        response = await register(**overrides)
        assert response.status_code == 201, response.text
        token = outbox[-1][1]
        verified = await client.post(
            "/v1/auth/verify-email", json={"token": token}
        )
        assert verified.status_code == 200, verified.text
        return response.json()["user"]

    return _verified


@pytest.fixture
def login_user(client: httpx.AsyncClient) -> Callable[..., Any]:
    """Return a helper that logs a user in."""

    async def _login(email: str, password: str) -> httpx.Response:
        return await client.post(
            "/v1/auth/login",
            json={"email": email, "password": password},
        )

    return _login
