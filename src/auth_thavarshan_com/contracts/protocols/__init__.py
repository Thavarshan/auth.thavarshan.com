"""Protocols shared across adapters and services."""

from __future__ import annotations

from auth_thavarshan_com.contracts.protocols.d1_statement import D1Statement
from auth_thavarshan_com.contracts.protocols.database import Database
from auth_thavarshan_com.contracts.protocols.email_change_repository import (
    EmailChangeRepository,
)
from auth_thavarshan_com.contracts.protocols.email_sender import EmailSender
from auth_thavarshan_com.contracts.protocols.invitation_repository import (
    InvitationRepository,
)
from auth_thavarshan_com.contracts.protocols.maintenance_repository import (
    MaintenanceRepository,
)
from auth_thavarshan_com.contracts.protocols.rate_limit_repository import (
    RateLimitRepository,
)
from auth_thavarshan_com.contracts.protocols.session_repository import (
    SessionRepository,
)
from auth_thavarshan_com.contracts.protocols.user_repository import (
    UserRepository,
)
from auth_thavarshan_com.contracts.protocols.verification_repository import (
    VerificationRepository,
)
from auth_thavarshan_com.contracts.protocols.webhook_repository import (
    WebhookRepository,
)

__all__ = [
    "D1Statement",
    "Database",
    "EmailChangeRepository",
    "EmailSender",
    "InvitationRepository",
    "MaintenanceRepository",
    "RateLimitRepository",
    "SessionRepository",
    "UserRepository",
    "VerificationRepository",
    "WebhookRepository",
]
