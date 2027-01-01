"""Queue sizes across all organizations, as numbers only, for monitoring."""

from alembic import op

revision = "0006"
down_revision = "0005"


def upgrade() -> None:
    op.execute("""CREATE FUNCTION queue_depths()
      RETURNS TABLE (queue text, items bigint)
      LANGUAGE sql SECURITY DEFINER SET search_path = public, pg_temp AS $$
        SELECT 'documents_waiting', count(*) FROM documents
          WHERE status = 'uploaded' AND attempts < 3
        UNION ALL SELECT 'investigations_waiting', count(*) FROM investigations
          WHERE status = 'queued'
        UNION ALL SELECT 'investigations_running', count(*) FROM investigations
          WHERE status = 'running' $$""")
    op.execute("REVOKE ALL ON FUNCTION queue_depths() FROM PUBLIC")
    op.execute("GRANT EXECUTE ON FUNCTION queue_depths() TO auditmind_app")


def downgrade() -> None:
    op.execute("DROP FUNCTION queue_depths()")
