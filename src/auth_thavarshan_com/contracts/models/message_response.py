"""Simple success message."""

from __future__ import annotations

from pydantic import BaseModel


class MessageResponse(BaseModel):
    """A simple success message."""

    message: str
