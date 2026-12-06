"""JWKS endpoint."""

from __future__ import annotations

from fastapi import APIRouter
from fastapi.responses import JSONResponse

from auth_thavarshan_com.api.dependencies import AccessTokenServiceDep

router = APIRouter()


@router.get("/.well-known/jwks.json")
async def jwks(token_service: AccessTokenServiceDep) -> JSONResponse:
    """Publish the Ed25519 public keys used to verify access tokens."""
    return JSONResponse(
        content=token_service.jwks(),
        headers={"Cache-Control": "public, max-age=300"},
    )
