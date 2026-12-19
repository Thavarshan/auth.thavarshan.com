"""Response model for an email-change request."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict


class EmailChangeResponse(BaseModel):
    """Report whether a verification email was submitted."""

    model_config = ConfigDict(extra="forbid")

    message: str
    email_verification_sent: bool
