"""Immutable value object for the active Ed25519 signing key."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from cryptography.hazmat.primitives.asymmetric.ed25519 import (
        Ed25519PrivateKey,
        Ed25519PublicKey,
    )


@dataclass(frozen=True)
class SigningKey:
    """The active Ed25519 signing key and its identifier.

    The JWT header contains the key ID.
    Verifiers use it to select the matching public key.
    """

    kid: str
    private_key: Ed25519PrivateKey
    public_key: Ed25519PublicKey
