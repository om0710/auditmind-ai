"""Alerts, cases and agent runs."""

from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None

TENANT = "nullif(current_setting('app.tenant_id', true), '')::uuid"
COMMON = """id uuid PRIMARY KEY,
  tenant_id uuid NOT NULL REFERENCES organizations(id),
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now()"""


def upgrade() -> None:
    op.execute(f"""CREATE TABLE cases ({COMMON},
      number varchar(20) NOT NULL,
      title varchar(300) NOT NULL,
      severity varchar(10) NOT NULL,
      status varchar(20) NOT NULL DEFAULT 'open' CHECK (status IN ('open','investigated')),
      record_ids jsonb NOT NULL,
      investigation_id uuid,
      exposure numeric(18,2),
      at_risk numeric(18,2),
      UNIQUE (tenant_id, id), UNIQUE (tenant_id, number))""")
    op.execute(f"""CREATE TABLE alerts ({COMMON},
      case_id uuid NOT NULL,
      FOREIGN KEY (tenant_id, case_id) REFERENCES cases(tenant_id, id),
      rule_id varchar(40) NOT NULL,
      rule_version varchar(10) NOT NULL,
      severity varchar(10) NOT NULL,
      title varchar(300) NOT NULL,
      observed varchar(300) NOT NULL,
      expected varchar(300) NOT NULL,
      amount numeric(18,2) NOT NULL,
      record_ids jsonb NOT NULL,
      fingerprint text NOT NULL,
      UNIQUE (tenant_id, fingerprint))""")
    op.execute(f"""CREATE TABLE agent_runs ({COMMON},
      case_id uuid,
      FOREIGN KEY (tenant_id, case_id) REFERENCES cases(tenant_id, id),
      investigation_id uuid NOT NULL,
      position integer NOT NULL,
      agent varchar(40) NOT NULL,
      status varchar(20) NOT NULL,
      summary varchar(600) NOT NULL,
      result jsonb NOT NULL,
      tool_calls jsonb NOT NULL,
      model varchar(60),
      input_tokens integer NOT NULL DEFAULT 0,
      output_tokens integer NOT NULL DEFAULT 0,
      duration_ms integer NOT NULL)""")
    for table, grants in (("cases", "SELECT, INSERT, UPDATE"), ("alerts", "SELECT, INSERT"),
                          ("agent_runs", "SELECT, INSERT")):
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        op.execute(f"""CREATE POLICY tenant_isolation ON {table}
          USING (tenant_id = {TENANT}) WITH CHECK (tenant_id = {TENANT})""")
        op.execute(f"GRANT {grants} ON {table} TO auditmind_app")


def downgrade() -> None:
    for table in ("agent_runs", "alerts", "cases"):
        op.execute(f"DROP TABLE {table}")
