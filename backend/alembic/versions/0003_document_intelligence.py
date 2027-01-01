"""Extracted pages, searchable chunks with embeddings, and the document work queue.

The vector extension is not "trusted": a superuser must be able to create it (or create it
beforehand, in which case the first statement does nothing).
"""

from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None

TENANT = "nullif(current_setting('app.tenant_id', true), '')::uuid"


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")
    op.execute("""ALTER TABLE documents
      ADD COLUMN detected_kind varchar(30),
      ADD COLUMN page_count integer,
      ADD COLUMN ocr_confidence numeric(5,2),
      ADD COLUMN suspicious boolean NOT NULL DEFAULT false,
      ADD COLUMN note varchar(400),
      ADD COLUMN attempts integer NOT NULL DEFAULT 0,
      ADD COLUMN claimed_at timestamptz""")
    op.execute("CREATE INDEX ix_documents_queue ON documents (status, created_at)")

    common = """id uuid PRIMARY KEY,
      tenant_id uuid NOT NULL REFERENCES organizations(id),
      created_at timestamptz NOT NULL DEFAULT now(),
      updated_at timestamptz NOT NULL DEFAULT now(),
      document_id uuid NOT NULL,
      FOREIGN KEY (tenant_id, document_id) REFERENCES documents(tenant_id, id),
      ordinal integer NOT NULL,
      page integer,
      locator varchar(100) NOT NULL,
      text text NOT NULL,
      UNIQUE (tenant_id, document_id, ordinal)"""
    op.execute(f"""CREATE TABLE document_pages ({common},
      method varchar(10) NOT NULL CHECK (method IN ('text','ocr')))""")
    op.execute(f"""CREATE TABLE document_chunks ({common},
      context varchar(300) NOT NULL,
      char_start integer NOT NULL,
      char_end integer NOT NULL,
      embedding vector(384) NOT NULL,
      search tsvector GENERATED ALWAYS AS
        (to_tsvector('english', context || ' ' || text)) STORED)""")
    op.execute("CREATE INDEX ix_chunks_search ON document_chunks USING gin (search)")
    # No vector index yet: exact search is accurate and fast at this size, whereas an
    # approximate index filtered by tenant can silently return too few rows.
    for table in ("document_pages", "document_chunks"):
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        op.execute(f"""CREATE POLICY tenant_isolation ON {table}
          USING (tenant_id = {TENANT}) WITH CHECK (tenant_id = {TENANT})""")
        op.execute(f"GRANT SELECT, INSERT, DELETE ON {table} TO auditmind_app")

    # The worker must find waiting documents before it knows their tenant. This function
    # claims one and returns only its two IDs.
    op.execute("CREATE POLICY owner_access ON documents TO CURRENT_USER USING (true)")
    op.execute("""CREATE FUNCTION claim_document()
      RETURNS TABLE (document_id uuid, tenant_id uuid)
      LANGUAGE sql SECURITY DEFINER SET search_path = public, pg_temp AS $$
        UPDATE documents SET status = 'extracting', claimed_at = now(), attempts = attempts + 1
        WHERE id = (
          SELECT d.id FROM documents d
          WHERE d.attempts < 3 AND (d.status = 'uploaded'
             OR (d.status = 'extracting' AND d.claimed_at < now() - interval '10 minutes'))
          ORDER BY d.created_at, d.id
          FOR UPDATE SKIP LOCKED LIMIT 1)
        RETURNING id, documents.tenant_id $$""")
    op.execute("REVOKE ALL ON FUNCTION claim_document() FROM PUBLIC")
    op.execute("GRANT EXECUTE ON FUNCTION claim_document() TO auditmind_app")


def downgrade() -> None:
    op.execute("DROP FUNCTION claim_document()")
    op.execute("DROP POLICY owner_access ON documents")
    op.execute("DROP TABLE document_chunks")
    op.execute("DROP TABLE document_pages")
    op.execute("DROP INDEX ix_documents_queue")
    op.execute("""ALTER TABLE documents DROP COLUMN detected_kind, DROP COLUMN page_count,
      DROP COLUMN ocr_confidence, DROP COLUMN suspicious, DROP COLUMN note,
      DROP COLUMN attempts, DROP COLUMN claimed_at""")
