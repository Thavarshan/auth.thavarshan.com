"""Bind application abstractions to their Worker-backed implementations.

Factories resolve environment and database resources from the active request,
then compose repositories and services at the API boundary.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from auth_thavarshan_com.api import dependencies
from auth_thavarshan_com.contracts.protocols.email_sender import EmailSender
from auth_thavarshan_com.contracts.protocols.session_repository import (
    SessionRepository,
)
from auth_thavarshan_com.contracts.protocols.user_repository import (
    UserRepository,
)
from auth_thavarshan_com.contracts.protocols.verification_repository import (
    VerificationRepository,
)
from auth_thavarshan_com.repositories.d1_session_repository import (
    D1SessionRepository,
)
from auth_thavarshan_com.repositories.d1_user_repository import D1UserRepository
from auth_thavarshan_com.repositories.d1_verification_repository import (
    D1VerificationRepository,
)
from auth_thavarshan_com.services.access_tokens import AccessTokenService
from auth_thavarshan_com.services.authentication import AuthenticationService
from auth_thavarshan_com.services.profile import ProfileService
from auth_thavarshan_com.services.registration import RegistrationService
from auth_thavarshan_com.services.resend_email_sender import ResendEmailSender
from auth_thavarshan_com.services.sessions import SessionService
from auth_thavarshan_com.services.verification import VerificationService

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


def _email_sender(request: Request) -> EmailSender:
    """Build the Resend adapter from the request's Worker environment."""
    return ResendEmailSender(dependencies.get_env(request))


def _access_token_service(request: Request) -> AccessTokenService:
    """Build the token service from the request's Worker environment."""
    return AccessTokenService(dependencies.get_env(request))


def register_services(container: ServiceContainer) -> None:
    """Register repository, email, and business-service factories.

    The nested factories compose dependencies through the same container so
    all adapters use resources associated with the current request.
    """

    def session_service(request: Request) -> SessionService:
        return SessionService(container.resolve(SessionRepository, request))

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
        )

    def verification_service(request: Request) -> VerificationService:
        return VerificationService(
            container.resolve(VerificationRepository, request)
        )

    def profile_service(request: Request) -> ProfileService:
        return ProfileService(container.resolve(UserRepository, request))

    container.bind(UserRepository, _user_repository)
    container.bind(SessionRepository, _session_repository)
    container.bind(VerificationRepository, _verification_repository)
    container.bind(EmailSender, _email_sender)
    container.bind(AccessTokenService, _access_token_service)
    container.bind(SessionService, session_service)
    container.bind(AuthenticationService, authentication_service)
    container.bind(RegistrationService, registration_service)
    container.bind(VerificationService, verification_service)
    container.bind(ProfileService, profile_service)
