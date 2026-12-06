"""Generic response model for simple success messages."""

from __future__ import annotations

from pydantic import BaseModel


class MessageResponse(BaseModel):
    """A simple success message returned by message-only endpoints."""

    message: str
