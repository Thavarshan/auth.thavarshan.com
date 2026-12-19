"""Bind application abstractions to their Worker-backed implementations.

Factories resolve environment and database resources from the active request,
then compose repositories and services at the API boundary.
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Any

from auth_thavarshan_com.api import dependencies
from auth_thavarshan_com.contracts.protocols.email_change_repository import (
    EmailChangeRepository,
)
from auth_thavarshan_com.contracts.protocols.email_sender import EmailSender
from auth_thavarshan_com.contracts.protocols.invitation_repository import (
    InvitationRepository,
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
from auth_thavarshan_com.services.email_changes import EmailChangeService
from auth_thavarshan_com.services.invitations import InvitationService
from auth_thavarshan_com.services.password_changes import PasswordChangeService
from auth_thavarshan_com.services.profile import ProfileService
from auth_thavarshan_com.services.rate_limiting import RateLimitService
from auth_thavarshan_com.services.registration import RegistrationService
from auth_thavarshan_com.services.resend_email_sender import ResendEmailSender
from auth_thavarshan_com.services.sessions import SessionService
from auth_thavarshan_com.services.verification import VerificationService
from auth_thavarshan_com.services.webhooks import (
    WebhookService,
    webhook_urls,
)

if TYPE_CHECKING:
    from fastapi import Request

    from auth_thavarshan_com.api.container import ServiceContainer


def _user_repository(request: Request) -> UserRepository:
    """Build the user repository for the request's D1 database."""
    return D1UserRepository(dependencies.get_db(request))


def _session_repository(request: Request) -> SessionRepository:
    """Build the session repository for the request's D1 database."""
    return D1SessionRepository(dependencies.get_db(request))


def _verification_repository(request: Request) -> VerificationRepository:
    """Build the verification repository for the request's D1 database."""
    return D1VerificationRepository(dependencies.get_db(request))


def _email_change_repository(request: Request) -> EmailChangeRepository:
    """Build the email-change repository for the request's D1 database."""
    return D1EmailChangeRepository(dependencies.get_db(request))


def _invitation_repository(request: Request) -> InvitationRepository:
    """Build the invitation repository for the request's D1 database."""
    return D1InvitationRepository(dependencies.get_db(request))


def _email_sender(request: Request) -> EmailSender:
    """Build the Resend adapter from the request's Worker environment."""
    return ResendEmailSender(dependencies.get_env(request))


def _access_token_service(request: Request) -> AccessTokenService:
    """Build the token service from the request's Worker environment."""
    return AccessTokenService(dependencies.get_env(request))


def _rate_limit_repository(request: Request) -> RateLimitRepository:
    """Build the rate-limit repository for the request's D1 database."""
    return D1RateLimitRepository(dependencies.get_db(request))


def _webhook_repository(request: Request) -> WebhookRepository:
    """Build the webhook outbox repository for the request's D1 database."""
    return D1WebhookRepository(dependencies.get_db(request))


def _webhook_service(request: Request) -> WebhookService:
    """Build the webhook emitter from the request's configured URLs."""
    return WebhookService(
        _webhook_repository(request),
        urls=webhook_urls(dependencies.get_env(request)),
    )


async def run_webhook_delivery(env: Any) -> None:
    """Deliver due webhooks; invoked by the Worker's scheduled handler."""
    db = getattr(env, "DB", None)
    if db is None:
        logging.getLogger(__name__).error(
            "Webhook delivery skipped: D1 binding DB is unavailable"
        )
        return
    service = WebhookService(D1WebhookRepository(db), urls=webhook_urls(env))
    await service.deliver_due(env)


def register_services(container: ServiceContainer) -> None:
    """Register repository, email, and business-service factories.

    The nested factories compose dependencies through the same container so
    all adapters use resources associated with the current request.
    """

    def session_service(request: Request) -> SessionService:
        return SessionService(
            container.resolve(SessionRepository, request),
            container.resolve(WebhookService, request),
            container.resolve(UserRepository, request),
        )

    def authentication_service(request: Request) -> AuthenticationService:
        return AuthenticationService(
            container.resolve(UserRepository, request),
            container.resolve(SessionService, request),
        )

    def registration_service(request: Request) -> RegistrationService:
        return RegistrationService(
            container.resolve(UserRepository, request),
            container.resolve(VerificationRepository, request),
            container.resolve(EmailSender, request),
            container.resolve(WebhookService, request),
        )

    def verification_service(request: Request) -> VerificationService:
        return VerificationService(
            container.resolve(VerificationRepository, request),
            container.resolve(UserRepository, request),
            container.resolve(WebhookService, request),
            container.resolve(EmailSender, request),
        )

    def profile_service(request: Request) -> ProfileService:
        return ProfileService(
            container.resolve(UserRepository, request),
            container.resolve(WebhookService, request),
            container.resolve(EmailSender, request),
        )

    def email_change_service(request: Request) -> EmailChangeService:
        return EmailChangeService(
            container.resolve(UserRepository, request),
            container.resolve(EmailChangeRepository, request),
            container.resolve(EmailSender, request),
            container.resolve(WebhookService, request),
        )

    def invitation_service(request: Request) -> InvitationService:
        return InvitationService(
            container.resolve(UserRepository, request),
            container.resolve(InvitationRepository, request),
            container.resolve(EmailSender, request),
            container.resolve(WebhookService, request),
        )

    def password_change_service(request: Request) -> PasswordChangeService:
        return PasswordChangeService(
            container.resolve(UserRepository, request),
            container.resolve(SessionService, request),
            container.resolve(EmailSender, request),
        )

    def rate_limit_service(request: Request) -> RateLimitService:
        return RateLimitService(
            container.resolve(RateLimitRepository, request),
            dependencies.get_env(request),
        )

    container.bind(RateLimitRepository, _rate_limit_repository)
    container.bind(RateLimitService, rate_limit_service)
    container.bind(WebhookRepository, _webhook_repository)
    container.bind(WebhookService, _webhook_service)
    container.bind(UserRepository, _user_repository)
    container.bind(SessionRepository, _session_repository)
    container.bind(VerificationRepository, _verification_repository)
    container.bind(EmailChangeRepository, _email_change_repository)
    container.bind(InvitationRepository, _invitation_repository)
    container.bind(EmailSender, _email_sender)
    container.bind(AccessTokenService, _access_token_service)
    container.bind(SessionService, session_service)
    container.bind(AuthenticationService, authentication_service)
    container.bind(RegistrationService, registration_service)
    container.bind(VerificationService, verification_service)
    container.bind(ProfileService, profile_service)
    container.bind(EmailChangeService, email_change_service)
    container.bind(InvitationService, invitation_service)
    container.bind(PasswordChangeService, password_change_service)
