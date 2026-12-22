# ruff: noqa: S608
"""Seed or update a permanent admin account in D1.

The script validates admin details with the same helpers used by the API,
delegates password hashing to Argonaut, and applies a single idempotent
upsert through Wrangler. Run it with ``--local`` for the local D1 database
or ``--remote`` for production.
"""

from __future__ import annotations

import argparse
import asyncio
import os
import shutil
import subprocess
import sys
import tempfile
import uuid
from pathlib import Path

from pydantic import EmailStr, TypeAdapter

from auth_thavarshan_com.core.passwords import validate_password_strength
from auth_thavarshan_com.core.time import now_iso
from auth_thavarshan_com.core.validation import (
    normalize_email,
    normalize_name,
    normalize_phone,
)
from auth_thavarshan_com.services.password_hasher import ArgonautPasswordHasher

ROOT = Path(__file__).resolve().parents[1]


def _required(name: str) -> str:
    """Read a required environment variable or exit with a clear message."""
    value = os.environ.get(name, "").strip()

    if not value:
        raise SystemExit(f"{name} is required")

    return value


def _sql_string(value: str) -> str:
    """Quote a value for the generated SQL script.

    This is only used for a local administrative script. Runtime API queries
    always use bound parameters.
    """
    return "'" + value.replace("'", "''") + "'"


def _build_sql(
    *,
    user_id: str,
    first_name: str,
    last_name: str,
    email: str,
    phone: str,
    password_hash: str,
    now: str,
) -> str:
    """Build the idempotent admin upsert statement.

    A matching email updates the existing row instead of inserting a duplicate.
    The original verification timestamp is preserved when one already exists.
    """
    values = {
        "id": _sql_string(user_id),
        "first_name": _sql_string(first_name),
        "last_name": _sql_string(last_name),
        "email": _sql_string(email),
        "phone": _sql_string(phone),
        "password_hash": _sql_string(password_hash),
        "now": _sql_string(now),
    }

    return f"""
INSERT INTO users (
  id, first_name, last_name, email, phone, password_hash,
  date_of_birth, is_active, is_admin, email_verified_at,
  phone_verified_at, last_login_at, created_at, updated_at
) VALUES (
  {values["id"]}, {values["first_name"]}, {values["last_name"]},
  {values["email"]}, {values["phone"]}, {values["password_hash"]},
  NULL, 1, 1, {values["now"]}, NULL, NULL, {values["now"]}, {values["now"]}
)
ON CONFLICT(email) DO UPDATE SET
  first_name = excluded.first_name,
  last_name = excluded.last_name,
  phone = excluded.phone,
  password_hash = excluded.password_hash,
  is_active = 1,
  is_admin = 1,
  email_verified_at = COALESCE(
    users.email_verified_at, excluded.email_verified_at
  ),
  updated_at = excluded.updated_at;
""".strip()


def main() -> None:
    """Apply the admin upsert to the selected D1 database."""
    parser = argparse.ArgumentParser(description=__doc__)
    target = parser.add_mutually_exclusive_group(required=True)
    target.add_argument("--local", action="store_true")
    target.add_argument("--remote", action="store_true")
    args = parser.parse_args()

    # Validate the email through Pydantic before using it in the SQL script.
    email = normalize_email(
        str(TypeAdapter(EmailStr).validate_python(_required("ADMIN_EMAIL")))
    )

    password = os.environ.get("ADMIN_PASSWORD", "")
    if not password:
        raise SystemExit("ADMIN_PASSWORD is required")

    try:
        validate_password_strength(password)
    except ValueError as exc:
        print(
            f"Warning: {exc}. The seeded account can still log in, "
            "but this password does not meet the registration policy.",
            file=sys.stderr,
        )

    password_hash = asyncio.run(
        ArgonautPasswordHasher.from_env(os.environ).hash_password(password)
    )
    sql = _build_sql(
        user_id=str(uuid.uuid4()),
        first_name=normalize_name(_required("ADMIN_FIRST_NAME")),
        last_name=normalize_name(_required("ADMIN_LAST_NAME")),
        email=email,
        phone=normalize_phone(_required("ADMIN_PHONE")),
        password_hash=password_hash,
        now=now_iso(),
    )

    # Wrangler is invoked through ``uv run`` so the same project environment
    # and lockfile are used as the rest of the tooling.
    uv = shutil.which("uv")
    if uv is None:
        raise SystemExit("uv is not installed or not on PATH")

    # ``d1 execute --file`` needs a real path, so write the generated SQL to a
    # temporary file and remove it afterwards.
    with tempfile.NamedTemporaryFile(
        "w", suffix=".sql", delete=False, encoding="utf-8"
    ) as handle:
        handle.write(sql)
        sql_path = Path(handle.name)

    try:
        subprocess.run(  # noqa: S603
            [
                uv,
                "run",
                "--no-sync",
                "pywrangler",
                "d1",
                "execute",
                "auth-thavarshan-com",
                "--remote" if args.remote else "--local",
                "--file",
                str(sql_path),
            ],
            cwd=ROOT,
            check=True,
        )
    finally:
        sql_path.unlink(missing_ok=True)

    print(f"Seeded admin {email}")


if __name__ == "__main__":
    main()
