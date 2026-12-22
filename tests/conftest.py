"""Shared fixtures and a small SQLite adapter for the D1 repository contract.

Tests exercise the real ASGI application while replacing Cloudflare bindings
with local database and environment objects.
"""

from __future__ import annotations

import base64
import sqlite3
from collections.abc import AsyncIterator, Callable, Iterator, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import httpx
import pytest
from argon2 import PasswordHasher
from argon2.exceptions import VerificationError
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from auth_thavarshan_com.api.providers import get_password_hasher
from auth_thavarshan_com.main import app
from auth_thavarshan_com.services import email_delivery

REAL_SEND_VERIFICATION_EMAIL = email_delivery.send_verification_email

DEFAULT_PASSWORD = "Str0ng-Passw0rd!2026"
_TEST_HASHER = PasswordHasher(
    time_cost=2,
    memory_cost=19_456,
    parallelism=1,
    hash_len=32,
    salt_len=16,
)
_TEST_DUMMY_HASH = _TEST_HASHER.hash("unused dummy password")
MIGRATIONS = sorted(
    (Path(__file__).resolve().parents[1] / "migrations").glob("*.sql")
)


@dataclass
class LocalResult:
    """Represent the rows and metadata returned by a D1 operation."""

    results: list[dict[str, Any]]
    meta: dict[str, Any]


class LocalStatement:
    """Mimic the prepared-statement methods used by the D1 adapter.

    Binding returns a new statement object so each test operation retains its
    own SQL parameters, like the Worker database API.
    """

    def __init__(
        self,
        database: LocalD1,
        sql: str,
        params: Sequence[Any] = (),
    ) -> None:
        """Create a prepared statement for the local D1 adapter."""
        self.database = database
        self.sql = sql
        self.params = tuple(params)

    def bind(self, *params: Any) -> LocalStatement:
        """Return a statement with the supplied bound parameters."""
        return LocalStatement(self.database, self.sql, params)

    async def run(self) -> LocalResult:
        """Execute the statement and return D1-shaped results."""
        return self.database.execute(self.sql, self.params)

    async def all(self) -> LocalResult:
        """Execute the statement and return all selected rows."""
        return self.database.execute(self.sql, self.params)

    async def first(self, column: str | None = None) -> Any:
        """Return the first selected row or the requested column value."""
        result = self.database.execute(self.sql, self.params)
        if not result.results:
            return None
        row = result.results[0]
        if column is not None:
            return row[column]
        return row

    async def raw(
        self,
        columnNames: bool = False,  # noqa: N803
    ) -> list[list[Any]]:
        """Return rows as lists, optionally prefixing the column names."""
        result = self.database.execute(self.sql, self.params)
        rows = [list(row.values()) for row in result.results]
        if columnNames and result.results:
            return [list(result.results[0].keys()), *rows]
        return rows


class LocalD1:
    """Provide the prepared-statement and batch surface used by repositories.

    The default creates a fresh in-memory database and applies migrations.
    Foreign-key enforcement matches the production schema.
    """

    def __init__(self, path: str = ":memory:") -> None:
        """Open a SQLite database and apply the project migrations."""
        self.connection = sqlite3.connect(path, isolation_level=None)
        self.connection.row_factory = sqlite3.Row
        self.connection.execute("PRAGMA foreign_keys = ON")
        for migration in MIGRATIONS:
            self.connection.executescript(migration.read_text(encoding="utf-8"))

    def prepare(self, sql: str) -> LocalStatement:
        """Create an unbound statement for ``sql``."""
        return LocalStatement(self, sql)

    def execute(self, sql: str, params: Sequence[Any]) -> LocalResult:
        """Run SQL with bound parameters and normalize the result metadata."""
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
        """Run a transaction and roll it back if any statement fails."""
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
        """Execute migration-style SQL and return D1-shaped metadata."""
        self.connection.executescript(sql)
        return {"count": 1, "duration": 0}


class TestEnv:
    """Hold configurable bindings expected by the application during tests."""

    def __init__(self, database: LocalD1, private_key: str) -> None:
        """Create the Worker bindings used by application tests."""
        self.DB = database
        self.JWT_PRIVATE_KEY = private_key
        self.ENVIRONMENT = "development"
        self.AUTH_ISSUER = "https://auth.thavarshan.com"
        self.AUTH_AUDIENCE = "auth.thavarshan.com"
        self.CORS_ALLOW_ORIGINS = "https://app.example.com"
        self.ARGONAUT_URL = "https://argonaut.example.test"
        self.ARGONAUT_HMAC_SECRET = "test-only-argonaut-secret-" * 2


class LocalPasswordHasher:
    """Use local Argon2 only in tests instead of contacting Argonaut."""

    async def hash_password(self, password: str) -> str:
        """Create an Argon2id hash using the production Argonaut parameters."""
        return _TEST_HASHER.hash(password)

    async def verify_password(
        self, password: str, password_hash: str | None
    ) -> bool:
        """Verify a stored hash or perform the unknown-account dummy check."""
        try:
            return (
                _TEST_HASHER.verify(password_hash or _TEST_DUMMY_HASH, password)
                if password_hash is not None
                else (_TEST_HASHER.verify(_TEST_DUMMY_HASH, password) and False)
            )
        except VerificationError:
            return False

    async def check_health(self) -> bool:
        """Report the test double as healthy."""
        return True


_LOCAL_PASSWORD_HASHER = LocalPasswordHasher()


@pytest.fixture(autouse=True)
def local_password_hasher() -> Iterator[None]:
    """Keep API tests independent from the deployed Argonaut service."""
    previous = app.dependency_overrides.get(get_password_hasher)
    app.dependency_overrides[get_password_hasher] = lambda: (
        _LOCAL_PASSWORD_HASHER
    )
    try:
        yield
    finally:
        if previous is None:
            app.dependency_overrides.pop(get_password_hasher, None)
        else:
            app.dependency_overrides[get_password_hasher] = previous


class EnvMiddleware:
    """Add the Worker-like environment binding to HTTP request scopes."""

    def __init__(self, application: Any, env: Any) -> None:
        """Wrap an ASGI app and provide its Worker environment."""
        self.application = application
        self.env = env

    async def __call__(
        self,
        scope: dict[str, Any],
        receive: Callable[[], Any],
        send: Callable[[Any], Any],
    ) -> None:
        """Pass the ASGI call through after adding the environment binding."""
        if scope["type"] in {"http", "websocket"}:
            scope["env"] = self.env
        await self.application(scope, receive, send)


@pytest.fixture(scope="session")
def private_key() -> str:
    """Generate one session-stable base64 Ed25519 seed for token tests."""
    key = Ed25519PrivateKey.generate()
    raw = key.private_bytes(
        serialization.Encoding.Raw,
        serialization.PrivateFormat.Raw,
        serialization.NoEncryption(),
    )
    return base64.b64encode(raw).decode("ascii")


@pytest.fixture
def env(private_key: str) -> Iterator[TestEnv]:
    """Yield a test environment and close its isolated database afterward."""
    database = LocalD1()
    try:
        yield TestEnv(database, private_key)
    finally:
        database.connection.close()


@pytest.fixture
async def client(env: TestEnv) -> AsyncIterator[httpx.AsyncClient]:
    """Yield an ASGI client backed by the local Worker environment adapter."""
    transport = httpx.ASGITransport(
        app=EnvMiddleware(app, env)  # type: ignore[arg-type]
    )
    async with httpx.AsyncClient(
        transport=transport, base_url="http://testserver"
    ) as http_client:
        yield http_client


@pytest.fixture
def outbox() -> list[tuple[str, str]]:
    """Collect recipient/token pairs emitted by registration tests."""
    return []


@pytest.fixture
def email_notices() -> list[tuple[str, str]]:
    """Collect old-address email-change notices."""
    return []


@pytest.fixture
def invitation_outbox() -> list[tuple[str, str]]:
    """Collect invitation recipients and raw setup tokens."""
    return []


@pytest.fixture(autouse=True)
def capture_email(
    monkeypatch: pytest.MonkeyPatch,
    outbox: list[tuple[str, str]],
    email_notices: list[tuple[str, str]],
    invitation_outbox: list[tuple[str, str]],
) -> None:
    """Patch the email boundary so tests do not contact an external provider."""

    async def fake_send(env: Any, *, to_email: str, token: str) -> bool:
        outbox.append((to_email, token))
        return True

    async def fake_send_email_change(
        env: Any, *, to_email: str, token: str
    ) -> bool:
        outbox.append((to_email, token))
        return True

    async def fake_send_invitation(
        env: Any, *, to_email: str, token: str
    ) -> bool:
        invitation_outbox.append((to_email, token))
        return True

    async def fake_email_change_notice(
        env: Any, *, to_email: str, new_email: str
    ) -> bool:
        email_notices.append((to_email, new_email))
        return True

    monkeypatch.setattr(email_delivery, "send_verification_email", fake_send)
    monkeypatch.setattr(
        email_delivery,
        "send_email_change_verification_email",
        fake_send_email_change,
    )
    monkeypatch.setattr(
        email_delivery, "send_invitation_email", fake_send_invitation
    )
    monkeypatch.setattr(
        email_delivery, "send_email_change_notice", fake_email_change_notice
    )


@pytest.fixture
def user_payload() -> dict[str, Any]:
    """Return the default valid registration body for API tests."""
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
    """Provide a registration helper that accepts payload overrides."""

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
        return await client.post("/v1/register", json=payload)

    return _register


@pytest.fixture
def verified_user(
    client: httpx.AsyncClient,
    register: Callable[..., Any],
    outbox: list[tuple[str, str]],
) -> Callable[..., Any]:
    """Provide a helper that registers a user and consumes its email token."""

    async def _verified(**overrides: Any) -> dict[str, Any]:
        response = await register(**overrides)
        assert response.status_code == 201, response.text
        token = outbox[-1][1]
        verified = await client.post("/v1/verify-email", json={"token": token})
        assert verified.status_code == 200, verified.text
        return response.json()["user"]

    return _verified


@pytest.fixture
def login_user(client: httpx.AsyncClient) -> Callable[..., Any]:
    """Provide a login helper using the public authentication endpoint."""

    async def _login(email: str, password: str) -> httpx.Response:
        return await client.post(
            "/v1/login",
            json={"email": email, "password": password},
        )

    return _login
