"""Public route for access-token verification keys."""

from __future__ import annotations

from fastapi import APIRouter
from fastapi.responses import JSONResponse

from auth_thavarshan_com.api.dependencies import AccessTokenServiceDep

router = APIRouter()


@router.get("/.well-known/jwks.json")
async def jwks(token_service: AccessTokenServiceDep) -> JSONResponse:
    """Publish configured Ed25519 public keys with a short public cache."""
    return JSONResponse(
        content=token_service.jwks(),
        headers={"Cache-Control": "public, max-age=300"},
    )
