"""Identity, access control and audit log, with row-level security.

Requires the role auditmind_app to exist (see infrastructure/scripts/create_app_role.sql).
"""

import sqlalchemy as sa

from alembic import op
from app.core.permissions import PERMISSIONS, ROLES

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None

TENANT = "nullif(current_setting('app.tenant_id', true), '')::uuid"
TENANT_TABLES = ["users", "user_roles", "refresh_tokens", "audit_logs"]


def upgrade() -> None:
    op.execute("""
    CREATE TABLE organizations (
      id uuid PRIMARY KEY,
      name varchar(200) NOT NULL,
      status varchar(20) NOT NULL DEFAULT 'active' CHECK (status IN ('active','suspended')),
      created_at timestamptz NOT NULL DEFAULT now(),
      updated_at timestamptz NOT NULL DEFAULT now())""")
    op.execute("""
    CREATE TABLE users (
      id uuid PRIMARY KEY,
      tenant_id uuid NOT NULL REFERENCES organizations(id),
      email varchar(320) NOT NULL CHECK (email = lower(email)),
      full_name varchar(200) NOT NULL,
      password_hash varchar(255) NOT NULL,
      is_active boolean NOT NULL DEFAULT true,
      failed_logins integer NOT NULL DEFAULT 0,
      locked_until timestamptz,
      created_at timestamptz NOT NULL DEFAULT now(),
      updated_at timestamptz NOT NULL DEFAULT now(),
      UNIQUE (email),
      UNIQUE (tenant_id, id))""")
    op.execute("CREATE TABLE roles (name varchar(50) PRIMARY KEY)")
    op.execute("""CREATE TABLE permissions (
      name varchar(50) PRIMARY KEY, description varchar(200) NOT NULL)""")
    op.execute("""CREATE TABLE role_permissions (
      role varchar(50) NOT NULL REFERENCES roles(name),
      permission varchar(50) NOT NULL REFERENCES permissions(name),
      PRIMARY KEY (role, permission))""")
    op.execute("""CREATE TABLE user_roles (
      tenant_id uuid NOT NULL REFERENCES organizations(id),
      user_id uuid NOT NULL,
      role varchar(50) NOT NULL REFERENCES roles(name),
      PRIMARY KEY (user_id, role),
      FOREIGN KEY (tenant_id, user_id) REFERENCES users(tenant_id, id))""")
    op.execute("""CREATE TABLE refresh_tokens (
      id uuid PRIMARY KEY,
      tenant_id uuid NOT NULL REFERENCES organizations(id),
      user_id uuid NOT NULL,
      family_id uuid NOT NULL,
      token_hash varchar(64) NOT NULL UNIQUE,
      expires_at timestamptz NOT NULL,
      used_at timestamptz,
      revoked_at timestamptz,
      created_at timestamptz NOT NULL DEFAULT now(),
      FOREIGN KEY (tenant_id, user_id) REFERENCES users(tenant_id, id))""")
    op.execute("CREATE INDEX ix_refresh_family ON refresh_tokens (tenant_id, family_id)")
    op.execute("""CREATE TABLE audit_logs (
      seq bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
      tenant_id uuid NOT NULL REFERENCES organizations(id),
      actor_user_id uuid,
      action varchar(80) NOT NULL,
      target_type varchar(50),
      target_id varchar(64),
      details jsonb NOT NULL,
      created_at timestamptz NOT NULL,
      prev_hash varchar(64) NOT NULL,
      hash varchar(64) NOT NULL)""")
    op.execute("CREATE INDEX ix_audit_tenant ON audit_logs (tenant_id, seq DESC)")

    roles = sa.table("roles", sa.column("name", sa.String))
    permissions = sa.table("permissions", sa.column("name", sa.String),
                           sa.column("description", sa.String))
    grants = sa.table("role_permissions", sa.column("role", sa.String),
                      sa.column("permission", sa.String))
    op.bulk_insert(roles, [{"name": role} for role in ROLES])
    op.bulk_insert(permissions, [{"name": n, "description": d} for n, d in PERMISSIONS.items()])
    op.bulk_insert(grants, [{"role": role, "permission": name}
                            for role, granted in ROLES.items() for name in sorted(granted)])

    op.execute("ALTER TABLE organizations ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE organizations FORCE ROW LEVEL SECURITY")
    op.execute(f"""CREATE POLICY tenant_isolation ON organizations
      USING (id = {TENANT}) WITH CHECK (id = {TENANT})""")
    op.execute("CREATE POLICY owner_access ON organizations TO CURRENT_USER USING (true)")
    for table in TENANT_TABLES:
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        op.execute(f"""CREATE POLICY tenant_isolation ON {table}
          USING (tenant_id = {TENANT}) WITH CHECK (tenant_id = {TENANT})""")

    # Login and refresh must find a row before the tenant is known. These two narrow
    # functions run as the owner; the policies below let the owner read those rows.
    for table in ("users", "refresh_tokens"):
        op.execute(f"CREATE POLICY owner_access ON {table} TO CURRENT_USER USING (true)")
    op.execute("""CREATE FUNCTION auth_find_user(p_email text)
      RETURNS TABLE (user_id uuid, tenant_id uuid)
      LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public, pg_temp
      AS $$ SELECT id, tenant_id FROM users WHERE email = lower(p_email) $$""")
    op.execute("""CREATE FUNCTION auth_find_refresh(p_hash text)
      RETURNS TABLE (token_id uuid, tenant_id uuid)
      LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public, pg_temp
      AS $$ SELECT id, tenant_id FROM refresh_tokens WHERE token_hash = p_hash $$""")

    op.execute("GRANT USAGE ON SCHEMA public TO auditmind_app")
    op.execute("GRANT SELECT, INSERT, UPDATE ON organizations, users, refresh_tokens "
               "TO auditmind_app")
    op.execute("GRANT SELECT, INSERT, DELETE ON user_roles TO auditmind_app")
    op.execute("GRANT SELECT, INSERT ON audit_logs TO auditmind_app")
    op.execute("GRANT SELECT ON roles, permissions, role_permissions TO auditmind_app")
    for function in ("auth_find_user(text)", "auth_find_refresh(text)"):
        op.execute(f"REVOKE ALL ON FUNCTION {function} FROM PUBLIC")
        op.execute(f"GRANT EXECUTE ON FUNCTION {function} TO auditmind_app")


def downgrade() -> None:
    op.execute("DROP FUNCTION auth_find_user(text)")
    op.execute("DROP FUNCTION auth_find_refresh(text)")
    for table in ("audit_logs", "refresh_tokens", "user_roles", "role_permissions",
                  "permissions", "roles", "users", "organizations"):
        op.execute(f"DROP TABLE {table}")
