"""Response model for a created invitation."""

from __future__ import annotations

from pydantic import BaseModel, EmailStr


class InvitationResponse(BaseModel):
    """Invitation metadata returned to the administrator."""

    id: str
    email: EmailStr
    email_sent: bool
