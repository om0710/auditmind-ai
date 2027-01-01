"""There is no sign-in: every request acts as one fixed local user (LOCAL_USER_EMAIL).

Roles, tenant isolation and the audit log still apply to that user. Never expose this to a
network: anyone who can reach the API can do everything the user can.
"""

import uuid
from dataclasses import dataclass

from fastapi import Depends, Request
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.errors import ApiError
from app.core.logging import tenant_id_var
from app.core.rate_limit import enforce_rate_limit
from app.database.session import get_session, set_tenant
from app.models.identity import Organization, RolePermission, User, UserRole


@dataclass(frozen=True)
class Principal:
    user_id: uuid.UUID
    tenant_id: uuid.UUID
    email: str
    full_name: str
    organization_name: str
    is_demo: bool
    roles: tuple[str, ...]
    permissions: frozenset[str]


def check_origin(request: Request) -> None:
    """Without tokens, this stops other websites open in the browser from changing data."""
    if get_settings().read_only:  # main.py already refuses every change
        return
    origin = request.headers.get("origin")
    if (request.method not in ("GET", "HEAD", "OPTIONS") and origin
            and origin not in get_settings().allowed_origins):
        raise ApiError(403, "Origin not allowed")


async def principal_for(session: AsyncSession, email: str) -> Principal:
    missing = ApiError(503, "No local user",
                       f"{email} does not exist or is disabled. Run `make seed`.")
    found = (await session.execute(
        text("SELECT * FROM auth_find_user(:email)"), {"email": email})).first()
    if found is None:
        raise missing
    await enforce_rate_limit(f"user:{found.user_id}", get_settings().api_rate_per_minute)
    await set_tenant(session, found.tenant_id)
    tenant_id_var.set(str(found.tenant_id))
    user = await session.scalar(select(User).where(User.id == found.user_id))
    organization = await session.get(Organization, found.tenant_id)
    if not user.is_active or organization.status != "active":
        raise missing
    roles = tuple(await session.scalars(
        select(UserRole.role).where(UserRole.user_id == user.id).order_by(UserRole.role)))
    permissions = frozenset(await session.scalars(
        select(RolePermission.permission).where(RolePermission.role.in_(roles))))
    if get_settings().read_only:
        permissions &= {"records:read", "audit:read"}
    return Principal(user.id, found.tenant_id, user.email, user.full_name, organization.name,
                     organization.is_demo, roles, permissions)


async def current_principal(
    request: Request, session: AsyncSession = Depends(get_session)
) -> Principal:
    check_origin(request)
    return await principal_for(session, get_settings().local_user_email)


def require(permission: str):
    async def check(principal: Principal = Depends(current_principal)) -> Principal:
        if permission not in principal.permissions:
            raise ApiError(403, "Not permitted", f"This action needs the {permission} permission.")
        return principal

    return check
