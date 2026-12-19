"""Request model for access-token introspection."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field


class IntrospectRequest(BaseModel):
    """Token to introspect, accepted by ``POST /v1/introspect``."""

    model_config = ConfigDict(extra="forbid")

    token: str = Field(min_length=16, max_length=2048)
