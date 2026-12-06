"""JWKS endpoint."""

from __future__ import annotations

from fastapi import APIRouter
from fastapi.responses import JSONResponse

from auth_thavarshan_com.api.dependencies import EnvDep
from auth_thavarshan_com.security.tokens.jwks import build_jwks

router = APIRouter()


@router.get("/.well-known/jwks.json")
async def jwks(env: EnvDep) -> JSONResponse:
    """Publish the Ed25519 public keys used to verify access tokens."""
    return JSONResponse(
        content=build_jwks(env),
        headers={"Cache-Control": "public, max-age=300"},
    )
