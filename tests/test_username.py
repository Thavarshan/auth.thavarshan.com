"""Public username (handle) generation, validation, and migration tests."""

from __future__ import annotations

import re
import sqlite3
from pathlib import Path
from typing import Any

import httpx
import jwt
import pytest

from auth_thavarshan_com.core.validation import (
    RESERVED_USERNAMES,
    normalize_username,
    slugify_username,
    username_base,
    username_candidate,
)

ROOT = Path(__file__).resolve().parents[1]


async def _headers(
    login_user: Any, user_payload: dict[str, Any]
) -> dict[str, str]:
    login = await login_user(user_payload["email"], user_payload["password"])
    assert login.status_code == 200, login.text
    return {"Authorization": f"Bearer {login.json()['access_token']}"}


def test_normalize_username_lowercases_and_trims() -> None:
    """User-supplied handles are trimmed and stored lowercase."""
    assert normalize_username("  Ada-Lovelace ") == "ada-lovelace"
    assert normalize_username("ada2") == "ada2"


@pytest.mark.parametrize(
    "value",
    [
        "ab",
        "a" * 31,
        "ada_lovelace",
        "ada lovelace",
        "-ada",
        "ada-",
        "ada--lovelace",
        "ada.lovelace",
        "admin",
        "ADMIN",
        "me",
    ],
)
def test_normalize_username_rejects_invalid(value: str) -> None:
    """Length, character, shape, and reserved-word rules are enforced."""
    with pytest.raises(ValueError):
        normalize_username(value)


def test_slugify_username_folds_text() -> None:
    """Slugs fold accents and collapse non-alphanumeric runs to hyphens."""
    assert slugify_username("Café & Tea!") == "cafe-tea"
    assert slugify_username("Mary-Jane O'Brien") == "mary-jane-o-brien"
    assert slugify_username("!!!") == "user"


def test_username_base_derivation() -> None:
    """The generated base is the full-name slug, always within the rules."""
    assert username_base("Ada", "Lovelace") == "ada-lovelace"
    assert username_base("A", "B") == "a-b"
    assert username_base("A", "!") == "a-user"
    assert username_base("!!!", "???") == "user"
    long_base = username_base(
        "AverylongfirstnameThatKeepsGoing",
        "AndaverylonglastnameThatAlsoKeepsGoingOn",
    )
    assert len(long_base) == 30
    assert not long_base.endswith("-")


def test_username_candidate_respects_length_cap() -> None:
    """Numeric suffixes never push a candidate past 30 characters."""
    candidate = username_candidate("a" * 30, 12)
    assert candidate == "a" * 27 + "-12"
    assert len(candidate) <= 30


async def test_register_generates_username(
    client: httpx.AsyncClient, user_payload: dict[str, Any]
) -> None:
    """Registration returns the generated username in the user profile."""
    response = await client.post("/v1/register", json=user_payload)
    assert response.status_code == 201, response.text
    assert response.json()["user"]["username"] == "ada-lovelace"


async def test_register_username_collision_gets_numeric_suffix(
    client: httpx.AsyncClient, user_payload: dict[str, Any]
) -> None:
    """A second user with the same name receives the ``-2`` suffix."""
    first = await client.post("/v1/register", json=user_payload)
    assert first.status_code == 201, first.text
    second_payload = {**user_payload, "email": "ada2@example.com"}
    second = await client.post("/v1/register", json=second_payload)
    assert second.status_code == 201, second.text
    assert second.json()["user"]["username"] == "ada-lovelace-2"


async def test_register_long_name_username_is_capped(
    client: httpx.AsyncClient, user_payload: dict[str, Any]
) -> None:
    """An unusually long name still yields a username within the 30-char cap."""
    user_payload["first_name"] = "AverylongfirstnameThatKeepsGoing"
    user_payload["last_name"] = "AndaverylonglastnameThatAlsoKeepsGoingOn"
    response = await client.post("/v1/register", json=user_payload)
    assert response.status_code == 201, response.text
    username = response.json()["user"]["username"]
    assert len(username) == 30
    assert not username.endswith("-")


async def test_register_symbolless_name_uses_fallback_handle(
    client: httpx.AsyncClient, user_payload: dict[str, Any]
) -> None:
    """Names with no slug content skip the reserved fallback handle."""
    user_payload["first_name"] = "!!!"
    user_payload["last_name"] = "???"
    response = await client.post("/v1/register", json=user_payload)
    assert response.status_code == 201, response.text
    assert response.json()["user"]["username"] == "user-2"


async def test_register_retries_on_username_unique_race(
    client: httpx.AsyncClient,
    user_payload: dict[str, Any],
    monkeypatch: Any,
) -> None:
    """A username unique-constraint race retries with the next suffix."""
    from auth_thavarshan_com.repositories.d1_user_repository import (
        D1UserRepository,
    )

    original_create = D1UserRepository.create
    attempts = {"count": 0}

    async def flaky_create(self: Any, **kwargs: Any) -> str:
        attempts["count"] += 1
        if attempts["count"] == 1:
            raise Exception("UNIQUE constraint failed: users.username")
        return await original_create(self, **kwargs)

    monkeypatch.setattr(D1UserRepository, "create", flaky_create)
    response = await client.post("/v1/register", json=user_payload)
    assert response.status_code == 201, response.text
    assert attempts["count"] == 2
    assert response.json()["user"]["username"] == "ada-lovelace-2"


async def test_patch_me_updates_username(
    client: httpx.AsyncClient,
    user_payload: dict[str, Any],
    verified_user: Any,
    login_user: Any,
) -> None:
    """PATCH can change the username; input is normalized to lowercase."""
    await verified_user()
    headers = await _headers(login_user, user_payload)
    response = await client.patch(
        "/v1/me", headers=headers, json={"username": "Ada-Countess"}
    )
    assert response.status_code == 200, response.text
    assert response.json()["username"] == "ada-countess"
    me = await client.get("/v1/me", headers=headers)
    assert me.json()["username"] == "ada-countess"


async def test_patch_me_keeping_same_username(
    client: httpx.AsyncClient,
    user_payload: dict[str, Any],
    verified_user: Any,
    login_user: Any,
) -> None:
    """Re-submitting the current username is not treated as a conflict."""
    await verified_user()
    headers = await _headers(login_user, user_payload)
    response = await client.patch(
        "/v1/me", headers=headers, json={"username": "ada-lovelace"}
    )
    assert response.status_code == 200, response.text
    assert response.json()["username"] == "ada-lovelace"


async def test_patch_me_rejects_taken_username(
    client: httpx.AsyncClient,
    user_payload: dict[str, Any],
    verified_user: Any,
    login_user: Any,
) -> None:
    """Another account's username returns ``409 username_in_use``."""
    await verified_user()
    await verified_user(email="ada2@example.com")
    headers = await _headers(login_user, user_payload)
    response = await client.patch(
        "/v1/me", headers=headers, json={"username": "ada-lovelace-2"}
    )
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "username_in_use"


async def test_patch_me_maps_username_unique_race(
    client: httpx.AsyncClient,
    user_payload: dict[str, Any],
    verified_user: Any,
    login_user: Any,
    monkeypatch: Any,
) -> None:
    """A unique-constraint race on update is reported as a conflict."""
    from auth_thavarshan_com.repositories.d1_user_repository import (
        D1UserRepository,
    )

    async def conflict(self: Any, *args: Any, **kwargs: Any) -> None:
        raise Exception("UNIQUE constraint failed: users.username")

    await verified_user()
    headers = await _headers(login_user, user_payload)
    monkeypatch.setattr(D1UserRepository, "update_profile", conflict)
    response = await client.patch(
        "/v1/me", headers=headers, json={"username": "ada-countess"}
    )
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "username_in_use"


@pytest.mark.parametrize(
    "value",
    ["ab", "a" * 31, "ada_lovelace", "-ada", "ada-", "ada--x", "admin", None],
)
async def test_patch_me_rejects_invalid_username(
    client: httpx.AsyncClient,
    user_payload: dict[str, Any],
    verified_user: Any,
    login_user: Any,
    value: Any,
) -> None:
    """PATCH applies the username validation rules, including non-null."""
    await verified_user()
    headers = await _headers(login_user, user_payload)
    response = await client.patch(
        "/v1/me", headers=headers, json={"username": value}
    )
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_error"


async def test_username_is_not_a_jwt_claim(
    user_payload: dict[str, Any],
    verified_user: Any,
    login_user: Any,
) -> None:
    """Usernames stay out of access-token claims per the proposal."""
    await verified_user()
    login = await login_user(user_payload["email"], user_payload["password"])
    assert login.status_code == 200, login.text
    claims = jwt.decode(
        login.json()["access_token"], options={"verify_signature": False}
    )
    assert "username" not in claims


def test_username_migration_backfills_existing_users() -> None:
    """0003 backfills slugs, numbers collisions, and enforces uniqueness."""
    connection = sqlite3.connect(":memory:")
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    for name in ("0001_initial.sql", "0002_admin.sql"):
        connection.executescript((ROOT / "migrations" / name).read_text())
    rows = [
        ("1", "Ada", "Lovelace", "a1@x.com", "2026-01-01T00:00:00Z"),
        ("2", "Ada", "Lovelace", "a2@x.com", "2026-01-02T00:00:00Z"),
        ("3", "José", "García", "j@x.com", "2026-01-03T00:00:00Z"),
        ("4", "Mary-Jane", "O'Brien", "m@x.com", "2026-01-04T00:00:00Z"),
    ]
    for user_id, first, last, email, created in rows:
        connection.execute(
            "INSERT INTO users (id, first_name, last_name, email, phone,"
            " password_hash, created_at, updated_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (
                user_id,
                first,
                last,
                email,
                "+14155552671",
                "hash",
                created,
                created,
            ),
        )

    connection.executescript(
        (ROOT / "migrations" / "0003_username.sql").read_text()
    )

    usernames = {
        row["id"]: row["username"]
        for row in connection.execute("SELECT id, username FROM users")
    }
    assert usernames == {
        "1": "ada-lovelace",
        "2": "ada-lovelace-2",
        "3": "jose-garcia",
        "4": "mary-jane-o-brien",
    }
    with pytest.raises(sqlite3.IntegrityError):
        connection.execute(
            "UPDATE users SET username = 'ada-lovelace' WHERE id = '2'"
        )
    connection.close()


def _migrated_usernames(
    rows: list[tuple[str, str, str, str]],
) -> dict[str, str | None]:
    """Apply 0001-0003 to rows of (id, first_name, last_name, created_at)."""
    connection = sqlite3.connect(":memory:")
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    for name in ("0001_initial.sql", "0002_admin.sql"):
        connection.executescript((ROOT / "migrations" / name).read_text())
    for user_id, first, last, created in rows:
        connection.execute(
            "INSERT INTO users (id, first_name, last_name, email, phone,"
            " password_hash, created_at, updated_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (
                user_id,
                first,
                last,
                f"{user_id}@example.com",
                "+14155552671",
                "hash",
                created,
                created,
            ),
        )
    connection.executescript(
        (ROOT / "migrations" / "0003_username.sql").read_text()
    )
    usernames = {
        row["id"]: row["username"]
        for row in connection.execute("SELECT id, username FROM users")
    }
    connection.close()
    return usernames


def _assert_valid_handles(usernames: dict[str, str | None]) -> None:
    """Every backfilled handle is present, valid, unreserved, and unique."""
    values = list(usernames.values())
    assert all(value is not None for value in values)
    assert len(set(values)) == len(values)
    for value in values:
        assert value is not None
        assert re.fullmatch(r"[a-z0-9]+(-[a-z0-9]+)*", value), value
        assert 3 <= len(value) <= 30, value
        assert value not in RESERVED_USERNAMES, value


def test_username_migration_suffix_clash_after_real_slug() -> None:
    """A suffixed handle must not steal a later user's real slug."""
    usernames = _migrated_usernames(
        [
            ("1", "Ada", "Lovelace", "2026-01-01T00:00:00Z"),
            ("2", "Ada", "Lovelace", "2026-01-02T00:00:00Z"),
            ("3", "Ada", "Lovelace 2", "2026-01-03T00:00:00Z"),
        ]
    )
    assert usernames == {
        "1": "ada-lovelace",
        "2": "ada-lovelace-2",
        "3": "ada-lovelace-2-2",
    }
    _assert_valid_handles(usernames)


def test_username_migration_suffix_clash_before_real_slug() -> None:
    """When the real slug came first, the duplicate skips past it."""
    usernames = _migrated_usernames(
        [
            ("1", "Ada", "Lovelace 2", "2026-01-01T00:00:00Z"),
            ("2", "Ada", "Lovelace", "2026-01-02T00:00:00Z"),
            ("3", "Ada", "Lovelace", "2026-01-03T00:00:00Z"),
        ]
    )
    assert usernames == {
        "1": "ada-lovelace-2",
        "2": "ada-lovelace",
        "3": "ada-lovelace-3",
    }
    _assert_valid_handles(usernames)


def test_username_migration_reserved_fallback_sequence() -> None:
    """Reserved fallbacks number as user-2, user-3, like runtime."""
    usernames = _migrated_usernames(
        [
            ("1", "!!!", "???", "2026-01-01T00:00:00Z"),
            ("2", "!!!", "???", "2026-01-02T00:00:00Z"),
        ]
    )
    assert usernames == {"1": "user-2", "2": "user-3"}
    _assert_valid_handles(usernames)


def test_username_migration_non_latin_and_accented_names() -> None:
    """Emoji/CJK names fall back; accented names fold like Python slugs."""
    usernames = _migrated_usernames(
        [
            ("1", "😀", "🎉", "2026-01-01T00:00:00Z"),
            ("2", "田中", "太郎", "2026-01-02T00:00:00Z"),
            ("3", "JOSÉ", "GARCÍA", "2026-01-03T00:00:00Z"),
            ("4", "Łukasz", "Żółwik", "2026-01-04T00:00:00Z"),
            ("5", "Søren", "Łøv", "2026-01-05T00:00:00Z"),
        ]
    )
    assert usernames == {
        "1": "user-2",
        "2": "user-3",
        "3": "jose-garcia",
        "4": "ukasz-zowik",
        "5": "sren-v",
    }
    _assert_valid_handles(usernames)


def test_username_migration_tab_and_long_names() -> None:
    """Tabs become separators and long duplicate slugs stay within 30."""
    usernames = _migrated_usernames(
        [
            ("1", "Ada\tAugusta", "Lovelace", "2026-01-01T00:00:00Z"),
            (
                "2",
                "AverylongfirstnameThatKeepsGoing",
                "AndaverylonglastnameThatAlsoKeepsGoingOn",
                "2026-01-02T00:00:00Z",
            ),
            (
                "3",
                "AverylongfirstnameThatKeepsGoing",
                "AndaverylonglastnameThatAlsoKeepsGoingOn",
                "2026-01-03T00:00:00Z",
            ),
        ]
    )
    assert usernames["1"] == "ada-augusta-lovelace"
    assert usernames["2"] is not None and len(usernames["2"]) == 30
    assert usernames["3"] is not None and usernames["3"].endswith("-2")
    assert usernames["3"] is not None and len(usernames["3"]) <= 30
    _assert_valid_handles(usernames)


def test_username_migration_deep_collision_chain_safety_net() -> None:
    """Collision chains beyond four passes are resolved by the safety net."""
    usernames = _migrated_usernames(
        [
            ("u1", "Ada", "Lovelace 2", "2026-01-01T00:00:00Z"),
            ("u2", "Ada", "Lovelace 3", "2026-01-02T00:00:00Z"),
            ("u3", "Ada", "Lovelace 4", "2026-01-03T00:00:00Z"),
            ("u4", "Ada", "Lovelace 5", "2026-01-04T00:00:00Z"),
            ("u5", "Ada", "Lovelace 6", "2026-01-05T00:00:00Z"),
            ("u6", "Ada", "Lovelace", "2026-01-06T00:00:00Z"),
            ("u7", "Ada", "Lovelace", "2026-01-07T00:00:00Z"),
        ]
    )
    _assert_valid_handles(usernames)
    assert len(set(usernames.values())) == 7


def test_username_migration_truncation_collision_safety() -> None:
    """Long names truncating to identical prefixes remain unique and valid."""
    usernames = _migrated_usernames(
        [
            (
                "u1",
                "Alexander-Maximilian",
                "Constantinople-Smith-Alpha",
                "2026-01-01T00:00:00Z",
            ),
            (
                "u2",
                "Alexander-Maximilian",
                "Constantinople-Smith-Beta",
                "2026-01-02T00:00:00Z",
            ),
            (
                "u3",
                "Alexander-Maximilian",
                "Constantinople-Smith-Gamma",
                "2026-01-03T00:00:00Z",
            ),
        ]
    )
    _assert_valid_handles(usernames)
    assert len(set(usernames.values())) == 3
