"""Error contracts for auth.thavarshan.com."""

from __future__ import annotations

from .admin_protected_error import AdminProtectedError
from .api_error import ApiError
from .duplicate_email_error import DuplicateEmailError
from .duplicate_username_error import DuplicateUsernameError
from .email_delivery_error import EmailDeliveryError
from .email_not_verified_error import EmailNotVerifiedError
from .email_unchanged_error import EmailUnchangedError
from .inactive_account_error import InactiveAccountError
from .invalid_credentials_error import InvalidCredentialsError
from .invalid_email_change_token_error import InvalidEmailChangeTokenError
from .invalid_refresh_token_error import InvalidRefreshTokenError
from .invalid_verification_token_error import InvalidVerificationTokenError
from .refresh_token_reuse_error import RefreshTokenReuseError
from .token_error import TokenError
from .user_not_found_error import UserNotFoundError

__all__ = [
    "AdminProtectedError",
    "ApiError",
    "DuplicateEmailError",
    "DuplicateUsernameError",
    "EmailDeliveryError",
    "EmailNotVerifiedError",
    "EmailUnchangedError",
    "InactiveAccountError",
    "InvalidCredentialsError",
    "InvalidEmailChangeTokenError",
    "InvalidRefreshTokenError",
    "InvalidVerificationTokenError",
    "RefreshTokenReuseError",
    "TokenError",
    "UserNotFoundError",
]
