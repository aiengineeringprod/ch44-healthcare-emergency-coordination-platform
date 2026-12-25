"""Authentication endpoints. Demo tokens come from the labelled dev issuer; disabled in production."""

from fastapi import APIRouter

from app.api.deps import CurrentPrincipal
from app.core.config import DEV_ISSUER, get_settings
from app.core.security import Principal, issue_dev_token, scopes_for_role
from app.domain.schemas import DevTokenIn, TokenOut

router = APIRouter(prefix="/v1/auth", tags=["auth"])


@router.post("/dev-token", response_model=TokenOut, summary="Issue a demo token (dev issuer only)",
             responses={403: {"description": "Dev issuer disabled"}, 422: {"description": "Unknown role"}})
async def dev_token(body: DevTokenIn) -> TokenOut:
    settings = get_settings()
    token = issue_dev_token(settings, role=body.role, tenant_id=body.tenant_id, subject=body.subject)
    return TokenOut(access_token=token, expires_in_minutes=settings.token_ttl_minutes, issuer=DEV_ISSUER,
                    role=body.role, scopes=sorted(scopes_for_role(body.role)))


@router.get("/me", summary="Return the authenticated principal", responses={401: {"description": "Unauthenticated"}})
async def me(principal: CurrentPrincipal) -> dict:
    p: Principal = principal
    return {"subject": p.subject, "tenant_id": p.tenant_id, "role": p.role, "scopes": sorted(p.scopes),
            "issuer": p.issuer}
