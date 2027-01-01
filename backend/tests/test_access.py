import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import create_async_engine

from app.api.deps import current_principal
from app.core.config import get_settings
from tests.helpers import PASSWORD, add_user, new_email, register


async def test_without_sign_in_requests_act_as_the_configured_user(app, make_client, monkeypatch):
    admin = await register(make_client())
    monkeypatch.setenv("LOCAL_USER_EMAIL", admin.email)
    get_settings.cache_clear()
    override = app.dependency_overrides.pop(current_principal)
    try:
        client = make_client()
        assert (await client.get("/api/me")).json()["email"] == admin.email
        foreign = await client.post("/api/monitoring/run",
                                    headers={"Origin": "https://evil.example"})
        assert foreign.status_code == 403
    finally:
        app.dependency_overrides[current_principal] = override
        monkeypatch.undo()
        get_settings.cache_clear()


async def test_roles_limit_what_users_can_do(make_client):
    admin = await register(make_client())
    auditor, _ = await add_user(admin, make_client(), "internal_auditor")
    assert (await auditor.get("/api/users")).status_code == 403
    assert (await auditor.get("/api/audit-logs")).status_code == 403
    denied = await auditor.post("/api/users", json={
        "email": new_email(), "full_name": "x", "password": PASSWORD, "roles": ["org_admin"]})
    assert denied.status_code == 403
    assert (await admin.get("/api/users")).status_code == 200


async def test_admin_cannot_grant_super_admin_or_lock_themselves_out(make_client):
    admin = await register(make_client())
    created = await admin.post("/api/users", json={
        "email": new_email(), "full_name": "x", "password": PASSWORD, "roles": ["super_admin"]})
    assert created.status_code == 422
    me = (await admin.get("/api/me")).json()
    for body in ({"is_active": False}, {"roles": ["internal_auditor"]}):
        assert (await admin.patch(f"/api/users/{me['id']}", json=body)).status_code == 409


async def test_role_change_and_deactivation_apply_immediately(make_client):
    admin = await register(make_client())
    user, user_id = await add_user(admin, make_client(), "audit_manager")
    assert (await user.get("/api/audit-logs")).status_code == 200
    await admin.patch(f"/api/users/{user_id}", json={"roles": ["read_only_reviewer"]})
    assert (await user.get("/api/audit-logs")).status_code == 403
    await admin.patch(f"/api/users/{user_id}", json={"is_active": False})
    assert (await user.get("/api/me")).status_code == 503


async def test_tenants_cannot_see_or_change_each_other(make_client):
    a = await register(make_client(), "Tenant A")
    b = await register(make_client(), "Tenant B")
    b_id = (await b.get("/api/me")).json()["id"]

    emails = [u["email"] for u in (await a.get("/api/users")).json()["items"]]
    assert emails == [a.email]
    assert (await a.patch(f"/api/users/{b_id}", json={"is_active": False})).status_code == 404
    log = (await a.get("/api/audit-logs")).json()["items"]
    assert log and {e["actor_email"] for e in log} == {a.email}
    assert (await b.get("/api/me")).status_code == 200


async def test_database_enforces_isolation_without_application_filters(make_client, database):
    a = await register(make_client(), "RLS A")
    b = await register(make_client(), "RLS B")
    a_org = (await a.get("/api/me")).json()["organization_id"]
    b_org = (await b.get("/api/me")).json()["organization_id"]

    engine = create_async_engine(database["app"])
    try:
        async with engine.connect() as c:
            for table in ("organizations", "users", "user_roles", "refresh_tokens",
                          "audit_logs"):
                assert await c.scalar(text(f"SELECT count(*) FROM {table}")) == 0, table
        async with engine.begin() as c:
            await c.execute(text("SELECT set_config('app.tenant_id', :t, true)"), {"t": a_org})
            assert await c.scalar(text("SELECT count(*) FROM users")) == 1
            assert await c.scalar(text("SELECT count(*) FROM organizations")) == 1
            hijack = await c.execute(
                text("UPDATE users SET full_name = 'x' WHERE tenant_id = :t"), {"t": b_org})
            assert hijack.rowcount == 0
        for statement in (
            "INSERT INTO user_roles SELECT :b, id, 'org_admin' FROM users",
            "UPDATE audit_logs SET action = 'x'",
            "DELETE FROM audit_logs",
        ):
            with pytest.raises(DBAPIError):
                async with engine.begin() as c:
                    await c.execute(
                        text("SELECT set_config('app.tenant_id', :t, true)"), {"t": a_org})
                    await c.execute(text(statement), {"b": b_org} if ":b" in statement else {})
    finally:
        await engine.dispose()


async def test_every_tenant_table_has_forced_row_level_security(database):
    engine = create_async_engine(database["owner"])
    async with engine.connect() as c:
        unprotected = (await c.execute(text("""
            SELECT c.relname FROM pg_class c
            JOIN pg_attribute a ON a.attrelid = c.oid AND a.attname = 'tenant_id'
            WHERE c.relkind = 'r' AND c.relnamespace = 'public'::regnamespace
              AND NOT (c.relrowsecurity AND c.relforcerowsecurity)"""))).all()
    await engine.dispose()
    assert unprotected == []


async def test_audit_chain_detects_tampering(make_client, database):
    admin = await register(make_client())
    await add_user(admin, make_client(), "internal_auditor")
    before = (await admin.get("/api/audit-logs/verify")).json()
    assert before["intact"] and before["checked"] >= 2

    org = (await admin.get("/api/me")).json()["organization_id"]
    engine = create_async_engine(database["owner"])
    async with engine.begin() as c:
        await c.execute(text("SELECT set_config('app.tenant_id', :t, true)"), {"t": org})
        changed = await c.execute(
            text("UPDATE audit_logs SET action = 'edited' WHERE action = 'user.created'"))
        assert changed.rowcount == 1
    await engine.dispose()
    after = (await admin.get("/api/audit-logs/verify")).json()
    assert not after["intact"] and after["first_broken_seq"]


async def test_health_reports_unconfigured_services_honestly(make_client):
    response = await make_client().get("/health/ready")
    assert response.status_code == 200
    assert response.json()["checks"] == {
        "database": "ok", "redis": "not_configured", "neo4j": "not_configured"}


async def test_read_only_demo_refuses_every_change(app, make_client, monkeypatch):
    admin = await register(make_client())
    monkeypatch.setenv("READ_ONLY", "true")
    get_settings.cache_clear()
    try:
        me = (await admin.get("/api/me")).json()
        assert me["read_only"] and set(me["permissions"]) <= {"records:read", "audit:read"}
        for method, path in (("post", "/api/vendors"), ("post", "/api/documents/upload"),
                             ("post", "/api/monitoring/run"), ("patch", "/api/users/x")):
            response = await admin.client.request(method, path, headers=admin.auth)
            assert response.status_code == 403, (path, response.status_code)
        assert (await admin.get("/api/vendors")).status_code == 200
    finally:
        monkeypatch.undo()
        get_settings.cache_clear()
