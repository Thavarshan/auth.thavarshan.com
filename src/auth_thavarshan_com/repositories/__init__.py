"""Cloudflare D1 implementations of the persistence contracts.

These adapters translate repository operations to prepared statements without
exposing database details to the application services.
"""

from __future__ import annotations

from auth_thavarshan_com.repositories.d1_email_change_repository import (
    D1EmailChangeRepository,
)
from auth_thavarshan_com.repositories.d1_invitation_repository import (
    D1InvitationRepository,
)
from auth_thavarshan_com.repositories.d1_session_repository import (
    D1SessionRepository,
)
from auth_thavarshan_com.repositories.d1_user_repository import D1UserRepository
from auth_thavarshan_com.repositories.d1_verification_repository import (
    D1VerificationRepository,
)

__all__ = [
    "D1EmailChangeRepository",
    "D1InvitationRepository",
    "D1SessionRepository",
    "D1UserRepository",
    "D1VerificationRepository",
]
