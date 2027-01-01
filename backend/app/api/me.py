from fastapi import APIRouter, Depends

from app.api.deps import Principal, current_principal
from app.core.config import get_settings
from app.schemas.identity import MeOut

router = APIRouter(prefix="/api", tags=["current user"])


@router.get("/me", response_model=MeOut)
async def me(principal: Principal = Depends(current_principal)):
    return MeOut(
        id=principal.user_id, email=principal.email, full_name=principal.full_name,
        organization_id=principal.tenant_id, organization_name=principal.organization_name,
        is_demo=principal.is_demo, read_only=get_settings().read_only,
        roles=list(principal.roles), permissions=sorted(principal.permissions),
    )
