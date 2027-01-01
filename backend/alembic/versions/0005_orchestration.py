"""Investigations, approvals, progress events and LangGraph checkpoint tables."""

from langgraph.checkpoint.postgres.base import BasePostgresSaver

from alembic import op

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None

TENANT = "nullif(current_setting('app.tenant_id', true), '')::uuid"
COMMON = """id uuid PRIMARY KEY,
  tenant_id uuid NOT NULL REFERENCES organizations(id),
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now()"""
CHECKPOINT_TABLES = ("checkpoints", "checkpoint_blobs", "checkpoint_writes")


def upgrade() -> None:
    op.execute("ALTER TABLE cases DROP CONSTRAINT cases_status_check")
    op.execute("""ALTER TABLE cases ADD CONSTRAINT cases_status_check CHECK (status IN
      ('open','investigating','investigated','awaiting_review','approved','rejected','failed')),
      ADD COLUMN version integer NOT NULL DEFAULT 1""")
    op.execute("""ALTER TABLE agent_runs ADD COLUMN round integer NOT NULL DEFAULT 1,
      ADD CONSTRAINT agent_runs_once UNIQUE (investigation_id, agent, round)""")
    op.execute(f"""CREATE TABLE investigations ({COMMON},
      case_id uuid NOT NULL,
      FOREIGN KEY (tenant_id, case_id) REFERENCES cases(tenant_id, id),
      started_by uuid NOT NULL,
      status varchar(20) NOT NULL DEFAULT 'queued'
        CHECK (status IN ('queued','running','awaiting_review','closed','failed')),
      attempts integer NOT NULL DEFAULT 0,
      claimed_at timestamptz,
      resume jsonb,
      UNIQUE (tenant_id, id))""")
    # At most one live investigation per case.
    op.execute("""CREATE UNIQUE INDEX one_live_investigation ON investigations (case_id)
      WHERE status IN ('queued','running','awaiting_review')""")
    op.execute(f"""CREATE TABLE approvals ({COMMON},
      case_id uuid NOT NULL,
      investigation_id uuid NOT NULL,
      FOREIGN KEY (tenant_id, case_id) REFERENCES cases(tenant_id, id),
      FOREIGN KEY (tenant_id, investigation_id) REFERENCES investigations(tenant_id, id),
      cycle integer NOT NULL,
      level varchar(10) NOT NULL CHECK (level IN ('auditor','manager')),
      status varchar(20) NOT NULL DEFAULT 'pending' CHECK (status IN
        ('pending','approved','rejected','escalated','evidence_requested')),
      decided_by uuid,
      decided_at timestamptz,
      comment varchar(1000))""")
    op.execute(f"""CREATE TABLE case_events ({COMMON},
      seq bigint GENERATED ALWAYS AS IDENTITY,
      investigation_id uuid NOT NULL,
      type varchar(40) NOT NULL,
      data jsonb NOT NULL)""")
    op.execute("CREATE INDEX ix_case_events ON case_events (investigation_id, seq)")
    for table, grants in (("investigations", "SELECT, INSERT, UPDATE"),
                          ("approvals", "SELECT, INSERT, UPDATE"),
                          ("case_events", "SELECT, INSERT")):
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        op.execute(f"""CREATE POLICY tenant_isolation ON {table}
          USING (tenant_id = {TENANT}) WITH CHECK (tenant_id = {TENANT})""")
        op.execute(f"GRANT {grants} ON {table} TO auditmind_app")

    # LangGraph's own tables, created here because the application role cannot create them.
    for version, statement in enumerate(BasePostgresSaver.MIGRATIONS):
        op.execute(statement.replace("CONCURRENTLY ", ""))
        op.execute(f"INSERT INTO checkpoint_migrations (v) VALUES ({version})")  # noqa: S608
    # They have no tenant column, so the thread ID carries it: "<tenant>:<investigation>".
    for table in CHECKPOINT_TABLES:
        own = "split_part(thread_id, ':', 1) = current_setting('app.tenant_id', true)"
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"CREATE POLICY tenant_isolation ON {table} USING ({own}) WITH CHECK ({own})")
        op.execute(f"GRANT SELECT, INSERT, UPDATE, DELETE ON {table} TO auditmind_app")

    op.execute("CREATE POLICY owner_access ON investigations TO CURRENT_USER USING (true)")
    op.execute("""CREATE FUNCTION claim_investigation(stale_seconds integer)
      RETURNS TABLE (investigation_id uuid, tenant_id uuid)
      LANGUAGE sql SECURITY DEFINER SET search_path = public, pg_temp AS $$
        UPDATE investigations SET status = 'running', claimed_at = now(),
               attempts = attempts + 1
        WHERE id = (
          SELECT i.id FROM investigations i
          WHERE i.status = 'queued' OR (i.status = 'running'
                AND i.claimed_at < now() - make_interval(secs => stale_seconds))
          ORDER BY i.created_at, i.id
          FOR UPDATE SKIP LOCKED LIMIT 1)
        RETURNING id, investigations.tenant_id $$""")
    op.execute("REVOKE ALL ON FUNCTION claim_investigation(integer) FROM PUBLIC")
    op.execute("GRANT EXECUTE ON FUNCTION claim_investigation(integer) TO auditmind_app")


def downgrade() -> None:
    op.execute("DROP FUNCTION claim_investigation(integer)")
    for table in (*CHECKPOINT_TABLES, "checkpoint_migrations", "case_events", "approvals",
                  "investigations"):
        op.execute(f"DROP TABLE {table}")
    op.execute("ALTER TABLE agent_runs DROP CONSTRAINT agent_runs_once, DROP COLUMN round")
    op.execute("ALTER TABLE cases DROP COLUMN version")
