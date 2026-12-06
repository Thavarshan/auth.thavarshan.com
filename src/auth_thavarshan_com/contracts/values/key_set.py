"""Immutable value object holding signing and verification keys."""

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
    """The active signing key and every accepted verification key.

    During key rotation the active key signs new tokens while older public keys
    remain available for verification until existing tokens expire.
    """

    signing: SigningKey
    public_keys: dict[str, Ed25519PublicKey]
