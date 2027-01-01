import uuid

from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import security
from app.core.errors import ApiError
from app.core.permissions import ASSIGNABLE_ROLES
from app.models.identity import User, UserRole
from app.schemas.identity import UserIn, UserOut, UserPage, UserPatch
from app.services import audit


def _check_roles(roles: list[str]) -> list[str]:
    unknown = set(roles) - set(ASSIGNABLE_ROLES)
    if unknown:
        raise ApiError(422, "Invalid role", f"Cannot assign: {', '.join(sorted(unknown))}")
    return sorted(set(roles))


async def _roles_by_user(session: AsyncSession, ids: list[uuid.UUID]) -> dict[uuid.UUID, list[str]]:
    result: dict[uuid.UUID, list[str]] = {i: [] for i in ids}
    rows = await session.execute(
        select(UserRole.user_id, UserRole.role).where(UserRole.user_id.in_(ids))
        .order_by(UserRole.role)
    )
    for user_id, role in rows:
        result[user_id].append(role)
    return result


def _out(user: User, roles: list[str]) -> UserOut:
    return UserOut(id=user.id, email=user.email, full_name=user.full_name,
                   is_active=user.is_active, roles=roles, created_at=user.created_at)


async def list_users(session: AsyncSession, tenant_id: uuid.UUID, limit: int,
                     cursor: str | None) -> UserPage:
    query = select(User).where(User.tenant_id == tenant_id).order_by(User.email).limit(limit + 1)
    if cursor:
        query = query.where(User.email > cursor)
    users = list(await session.scalars(query))
    more, users = len(users) > limit, users[:limit]
    roles = await _roles_by_user(session, [u.id for u in users])
    return UserPage(items=[_out(u, roles[u.id]) for u in users],
                    next_cursor=users[-1].email if more else None)


async def create_user(session: AsyncSession, tenant_id: uuid.UUID, actor_id: uuid.UUID,
                      data: UserIn) -> UserOut:
    roles = _check_roles(data.roles)
    user = User(id=uuid.uuid4(), tenant_id=tenant_id, email=data.email.lower(),
                full_name=data.full_name,
                password_hash=security.hash_password(data.password))
    session.add(user)
    try:
        await session.flush()
    except IntegrityError:
        await session.rollback()
        raise ApiError(409, "Email already registered") from None
    session.add_all(UserRole(tenant_id=tenant_id, user_id=user.id, role=r) for r in roles)
    await audit.record(session, tenant_id, "user.created", actor_id, "user", user.id,
                       {"roles": roles})
    await session.commit()
    await session.refresh(user)
    return _out(user, roles)


async def update_user(session: AsyncSession, tenant_id: uuid.UUID, actor_id: uuid.UUID,
                      user_id: uuid.UUID, data: UserPatch) -> UserOut:
    user = await session.scalar(
        select(User).where(User.id == user_id, User.tenant_id == tenant_id).with_for_update()
    )
    if user is None:
        raise ApiError(404, "User not found")
    current = (await _roles_by_user(session, [user.id]))[user.id]
    roles = current if data.roles is None else _check_roles(data.roles)
    # Prevents an organization from locking itself out.
    if user.id == actor_id and (data.is_active is False or "org_admin" not in roles):
        raise ApiError(409, "You cannot remove your own administrator access")

    changes: dict = {}
    if data.full_name is not None and data.full_name != user.full_name:
        user.full_name = changes["full_name"] = data.full_name
    if roles != current:
        await session.execute(delete(UserRole).where(UserRole.user_id == user.id))
        session.add_all(UserRole(tenant_id=tenant_id, user_id=user.id, role=r) for r in roles)
        changes["roles"] = {"from": current, "to": roles}
    if data.is_active is not None and data.is_active != user.is_active:
        user.is_active = changes["is_active"] = data.is_active
    if changes:
        await audit.record(session, tenant_id, "user.updated", actor_id, "user", user.id, changes)
    await session.commit()
    await session.refresh(user)
    return _out(user, roles)
