"""Verification key-set value."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from cryptography.hazmat.primitives.asymmetric.ed25519 import (
        Ed25519PublicKey,
    )

    from auth_thavarshan_com.contracts.values.signing_key import SigningKey


@dataclass(frozen=True)
class KeySet:
    """The active signing key and every accepted verification key."""

    signing: SigningKey
    public_keys: dict[str, Ed25519PublicKey]
