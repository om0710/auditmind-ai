import uuid

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import Principal, require
from app.core.permissions import ASSIGNABLE_ROLES
from app.database.session import get_session
from app.models.identity import AuditLog, User
from app.schemas.identity import (
    AuditOut,
    AuditPage,
    ChainStatus,
    UserIn,
    UserOut,
    UserPage,
    UserPatch,
)
from app.services import audit, users

router = APIRouter(prefix="/api", tags=["administration"])

# current_principal and these handlers share one request session, so the tenant is already set.


@router.get("/roles", response_model=list[str])
async def list_roles(_: Principal = Depends(require("users:manage"))):
    return ASSIGNABLE_ROLES


@router.get("/users", response_model=UserPage)
async def list_users(limit: int = Query(50, ge=1, le=200), cursor: str | None = None,
                     principal: Principal = Depends(require("users:manage")),
                     session: AsyncSession = Depends(get_session)):
    return await users.list_users(session, principal.tenant_id, limit, cursor)


@router.post("/users", response_model=UserOut, status_code=201)
async def create_user(data: UserIn, principal: Principal = Depends(require("users:manage")),
                      session: AsyncSession = Depends(get_session)):
    return await users.create_user(session, principal.tenant_id, principal.user_id, data)


@router.patch("/users/{user_id}", response_model=UserOut)
async def update_user(user_id: uuid.UUID, data: UserPatch,
                      principal: Principal = Depends(require("users:manage")),
                      session: AsyncSession = Depends(get_session)):
    return await users.update_user(session, principal.tenant_id, principal.user_id, user_id, data)


@router.get("/audit-logs", response_model=AuditPage)
async def audit_logs(limit: int = Query(50, ge=1, le=200), cursor: int | None = None,
                     principal: Principal = Depends(require("audit:read")),
                     session: AsyncSession = Depends(get_session)):
    query = (
        select(AuditLog, User.email)
        .outerjoin(User, User.id == AuditLog.actor_user_id)
        .where(AuditLog.tenant_id == principal.tenant_id)
        .order_by(AuditLog.seq.desc())
        .limit(limit + 1)
    )
    if cursor:
        query = query.where(AuditLog.seq < cursor)
    rows = (await session.execute(query)).all()
    more, rows = len(rows) > limit, rows[:limit]
    return AuditPage(
        items=[AuditOut(seq=r.seq, action=r.action, actor_email=email, target_type=r.target_type,
                        target_id=r.target_id, details=r.details, created_at=r.created_at)
               for r, email in rows],
        next_cursor=rows[-1][0].seq if more else None,
    )


@router.get("/audit-logs/verify", response_model=ChainStatus)
async def verify_audit_log(principal: Principal = Depends(require("audit:read")),
                           session: AsyncSession = Depends(get_session)):
    checked, broken = await audit.verify_chain(session, principal.tenant_id)
    return ChainStatus(intact=broken is None, checked=checked, first_broken_seq=broken)
