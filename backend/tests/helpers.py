import uuid
from dataclasses import dataclass

import httpx

from app.core import security
from app.database.session import new_session, set_tenant
from app.models.identity import Organization, User, UserRole
from app.services import audit

PASSWORD = "correct-horse-battery-1"  # noqa: S105 - test database only


@dataclass
class Account:
    client: httpx.AsyncClient
    email: str

    @property
    def auth(self) -> dict[str, str]:
        return {"X-Test-User": self.email}

    async def get(self, url, **kw):
        return await self.client.get(url, headers=self.auth, **kw)

    async def post(self, url, **kw):
        return await self.client.post(url, headers=self.auth, **kw)

    async def patch(self, url, **kw):
        return await self.client.patch(url, headers=self.auth, **kw)


def new_email(prefix: str = "user") -> str:
    return f"{prefix}-{uuid.uuid4().hex[:10]}@example.com"


async def register(client, org="Acme Test") -> Account:
    """A new organization with one administrator, written straight to the database."""
    tenant, user, email = uuid.uuid4(), uuid.uuid4(), new_email("admin")
    async with new_session() as session:
        await set_tenant(session, tenant)
        session.add(Organization(id=tenant, name=org))
        await session.flush()
        session.add(User(id=user, tenant_id=tenant, email=email, full_name="Admin",
                         password_hash=security.hash_password(PASSWORD)))
        await session.flush()
        session.add(UserRole(tenant_id=tenant, user_id=user, role="org_admin"))
        await audit.record(session, tenant, "organization.registered", user,
                           "organization", tenant)
        await session.commit()
    return Account(client, email)


async def add_user(admin: Account, client, role: str) -> tuple[Account, str]:
    email = new_email(role)
    created = await admin.post("/api/users", json={
        "email": email, "full_name": role, "password": PASSWORD, "roles": [role]})
    assert created.status_code == 201, created.text
    return Account(client, email), created.json()["id"]
