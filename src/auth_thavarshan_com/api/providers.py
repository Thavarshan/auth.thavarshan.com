"""FastAPI providers that compose repositories and application services."""

# FastAPI resolves these protocol annotations at runtime for dependency
# injection.
# ruff: noqa: TC001

from __future__ import annotations

import logging
from collections.abc import Mapping
from typing import Annotated, Any, cast

from fastapi import Depends, Request

from auth_thavarshan_com.api.resources import get_db, get_env
from auth_thavarshan_com.contracts.protocols.email_change_repository import (
    EmailChangeRepository,
)
from auth_thavarshan_com.contracts.protocols.email_sender import EmailSender
from auth_thavarshan_com.contracts.protocols.invitation_repository import (
    InvitationRepository,
)
from auth_thavarshan_com.contracts.protocols.password_hasher import (
    PasswordHasher,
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
from auth_thavarshan_com.repositories.d1_email_change_repository import (
    D1EmailChangeRepository,
)
from auth_thavarshan_com.repositories.d1_invitation_repository import (
    D1InvitationRepository,
)
from auth_thavarshan_com.repositories.d1_maintenance_repository import (
    D1MaintenanceRepository,
)
from auth_thavarshan_com.repositories.d1_rate_limit_repository import (
    D1RateLimitRepository,
)
from auth_thavarshan_com.repositories.d1_session_repository import (
    D1SessionRepository,
)
from auth_thavarshan_com.repositories.d1_user_repository import D1UserRepository
from auth_thavarshan_com.repositories.d1_verification_repository import (
    D1VerificationRepository,
)
from auth_thavarshan_com.repositories.d1_webhook_repository import (
    D1WebhookRepository,
)
from auth_thavarshan_com.services.access_tokens import AccessTokenService
from auth_thavarshan_com.services.authentication import AuthenticationService
from auth_thavarshan_com.services.database_maintenance import (
    DatabaseMaintenanceService,
)
from auth_thavarshan_com.services.email_changes import EmailChangeService
from auth_thavarshan_com.services.invitations import InvitationService
from auth_thavarshan_com.services.password_changes import PasswordChangeService
from auth_thavarshan_com.services.password_hasher import ArgonautPasswordHasher
from auth_thavarshan_com.services.profile import ProfileService
from auth_thavarshan_com.services.rate_limiting import RateLimitService
from auth_thavarshan_com.services.registration import RegistrationService
from auth_thavarshan_com.services.resend_email_sender import ResendEmailSender
from auth_thavarshan_com.services.sessions import SessionService
from auth_thavarshan_com.services.user_management import UserManagementService
from auth_thavarshan_com.services.verification import VerificationService
from auth_thavarshan_com.services.webhooks import WebhookService, webhook_urls

logger = logging.getLogger(__name__)


def get_user_repository(request: Request) -> UserRepository:
    """Provide the user repository bound to this request's D1 database."""
    return D1UserRepository(get_db(request))


def get_session_repository(request: Request) -> SessionRepository:
    """Provide the refresh-session repository."""
    return D1SessionRepository(get_db(request))


def get_verification_repository(request: Request) -> VerificationRepository:
    """Provide the email-verification repository."""
    return D1VerificationRepository(get_db(request))


def get_email_change_repository(request: Request) -> EmailChangeRepository:
    """Provide the email-change repository."""
    return D1EmailChangeRepository(get_db(request))


def get_invitation_repository(request: Request) -> InvitationRepository:
    """Provide the invitation repository."""
    return D1InvitationRepository(get_db(request))


def get_rate_limit_repository(request: Request) -> RateLimitRepository:
    """Provide the rate-limit repository."""
    return D1RateLimitRepository(get_db(request))


def get_webhook_repository(request: Request) -> WebhookRepository:
    """Provide the webhook outbox repository."""
    return D1WebhookRepository(get_db(request))


def get_email_sender(request: Request) -> EmailSender:
    """Provide the configured Resend-backed email sender."""
    return ResendEmailSender(get_env(request))


def get_access_token_service(request: Request) -> AccessTokenService:
    """Provide access-token operations for this Worker environment."""
    return AccessTokenService(get_env(request))


def get_password_hasher(request: Request) -> PasswordHasher:
    """Provide the Argonaut client configured for this Worker environment."""
    return ArgonautPasswordHasher.from_env(get_env(request))


def get_webhook_service(
    request: Request,
    repository: Annotated[WebhookRepository, Depends(get_webhook_repository)],
) -> WebhookService:
    """Provide an event emitter configured for this environment."""
    return WebhookService(
        repository,
        urls=webhook_urls(get_env(request)),
    )


def get_session_service(
    sessions: Annotated[SessionRepository, Depends(get_session_repository)],
    webhooks: Annotated[WebhookService, Depends(get_webhook_service)],
    users: Annotated[UserRepository, Depends(get_user_repository)],
) -> SessionService:
    """Compose refresh-session operations and their persistence adapters."""
    return SessionService(sessions, webhooks, users)


def get_authentication_service(
    users: Annotated[UserRepository, Depends(get_user_repository)],
    sessions: Annotated[SessionService, Depends(get_session_service)],
    password_hasher: Annotated[PasswordHasher, Depends(get_password_hasher)],
) -> AuthenticationService:
    """Compose credential authentication and session creation."""
    return AuthenticationService(users, sessions, password_hasher)


def get_registration_service(
    users: Annotated[UserRepository, Depends(get_user_repository)],
    verifications: Annotated[
        VerificationRepository, Depends(get_verification_repository)
    ],
    emails: Annotated[EmailSender, Depends(get_email_sender)],
    webhooks: Annotated[WebhookService, Depends(get_webhook_service)],
    password_hasher: Annotated[PasswordHasher, Depends(get_password_hasher)],
) -> RegistrationService:
    """Compose account registration and email verification delivery."""
    return RegistrationService(
        users, verifications, emails, password_hasher, webhooks
    )


def get_verification_service(
    verifications: Annotated[
        VerificationRepository, Depends(get_verification_repository)
    ],
    users: Annotated[UserRepository, Depends(get_user_repository)],
    webhooks: Annotated[WebhookService, Depends(get_webhook_service)],
    emails: Annotated[EmailSender, Depends(get_email_sender)],
) -> VerificationService:
    """Compose email-token verification and account notification."""
    return VerificationService(verifications, users, webhooks, emails)


def get_profile_service(
    users: Annotated[UserRepository, Depends(get_user_repository)],
    webhooks: Annotated[WebhookService, Depends(get_webhook_service)],
    emails: Annotated[EmailSender, Depends(get_email_sender)],
) -> ProfileService:
    """Compose self-service profile operations."""
    return ProfileService(users, webhooks, emails)


def get_user_management_service(
    users: Annotated[UserRepository, Depends(get_user_repository)],
    webhooks: Annotated[WebhookService, Depends(get_webhook_service)],
) -> UserManagementService:
    """Compose administrator user-management operations."""
    return UserManagementService(users, webhooks)


def get_email_change_service(
    users: Annotated[UserRepository, Depends(get_user_repository)],
    changes: Annotated[
        EmailChangeRepository, Depends(get_email_change_repository)
    ],
    emails: Annotated[EmailSender, Depends(get_email_sender)],
    webhooks: Annotated[WebhookService, Depends(get_webhook_service)],
    password_hasher: Annotated[PasswordHasher, Depends(get_password_hasher)],
) -> EmailChangeService:
    """Compose the email-change workflow."""
    return EmailChangeService(users, changes, emails, password_hasher, webhooks)


def get_password_change_service(
    users: Annotated[UserRepository, Depends(get_user_repository)],
    sessions: Annotated[SessionService, Depends(get_session_service)],
    emails: Annotated[EmailSender, Depends(get_email_sender)],
    password_hasher: Annotated[PasswordHasher, Depends(get_password_hasher)],
) -> PasswordChangeService:
    """Compose authenticated password changes."""
    return PasswordChangeService(users, sessions, emails, password_hasher)


def get_invitation_service(
    users: Annotated[UserRepository, Depends(get_user_repository)],
    invitations: Annotated[
        InvitationRepository, Depends(get_invitation_repository)
    ],
    emails: Annotated[EmailSender, Depends(get_email_sender)],
    webhooks: Annotated[WebhookService, Depends(get_webhook_service)],
    password_hasher: Annotated[PasswordHasher, Depends(get_password_hasher)],
) -> InvitationService:
    """Compose administrator invitations and password setup."""
    return InvitationService(
        users, invitations, emails, password_hasher, webhooks
    )


def get_rate_limit_service(
    request: Request,
    limits: Annotated[RateLimitRepository, Depends(get_rate_limit_repository)],
) -> RateLimitService:
    """Compose request-specific rate limits and configuration."""
    return RateLimitService(limits, get_env(request))


AccessTokenServiceDep = Annotated[
    AccessTokenService, Depends(get_access_token_service)
]
AuthenticationServiceDep = Annotated[
    AuthenticationService, Depends(get_authentication_service)
]
EmailChangeServiceDep = Annotated[
    EmailChangeService, Depends(get_email_change_service)
]
InvitationServiceDep = Annotated[
    InvitationService, Depends(get_invitation_service)
]
PasswordChangeServiceDep = Annotated[
    PasswordChangeService, Depends(get_password_change_service)
]
ProfileServiceDep = Annotated[ProfileService, Depends(get_profile_service)]
RateLimitServiceDep = Annotated[
    RateLimitService, Depends(get_rate_limit_service)
]
RegistrationServiceDep = Annotated[
    RegistrationService, Depends(get_registration_service)
]
SessionServiceDep = Annotated[SessionService, Depends(get_session_service)]
UserManagementServiceDep = Annotated[
    UserManagementService, Depends(get_user_management_service)
]
UserRepositoryDep = Annotated[UserRepository, Depends(get_user_repository)]
VerificationServiceDep = Annotated[
    VerificationService, Depends(get_verification_service)
]


async def run_webhook_delivery(env: Any) -> None:
    """Deliver due webhooks; invoked by the Worker's scheduled handler."""
    db = _database_binding(env)
    if db is None:
        logger.error("Webhook delivery skipped: D1 binding DB is unavailable")
        return
    service = WebhookService(D1WebhookRepository(db), urls=webhook_urls(env))
    await service.deliver_due(env)


async def run_database_cleanup(env: Any) -> None:
    """Run one bounded D1 retention-cleanup batch from the daily cron."""
    db = _database_binding(env)
    if db is None:
        logger.error("D1 cleanup skipped: binding DB is unavailable")
        return
    service = DatabaseMaintenanceService(D1MaintenanceRepository(db), env)
    await service.cleanup()


def _database_binding(env: Any) -> Any:
    """Return the D1 binding from Worker attribute or mapping environments."""
    db = cast("Any", getattr(env, "DB", None))
    if db is None and isinstance(env, Mapping):
        mapping = cast("Mapping[str, Any]", env)
        db = mapping.get("DB")
    return db
