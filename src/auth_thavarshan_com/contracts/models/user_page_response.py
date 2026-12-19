"""Cursor-paginated public user response."""

from __future__ import annotations

from pydantic import BaseModel, Field

from auth_thavarshan_com.contracts.models.user_response import UserResponse


class UserPageResponse(BaseModel):
    """One stable ID-ordered page of public user records."""

    items: list[UserResponse]
    limit: int = Field(ge=1, le=100)
    next_cursor: str | None
