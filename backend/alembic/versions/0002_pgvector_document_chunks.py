"""pgvector extension and document_chunks table for the ingestion pipeline (RAG over synthetic corpus).

Revision ID: 0002_pgvector_chunks
Revises: 0001_core_schema
"""

from alembic import op

revision = "0002_pgvector_chunks"
down_revision = "0001_core_schema"
branch_labels = None
depends_on = None

EMBEDDING_DIM = 384


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")
    op.execute(
        f"""
        CREATE TABLE IF NOT EXISTS document_chunks (
            id UUID PRIMARY KEY,
            tenant_id VARCHAR(64) NOT NULL,
            run_id UUID NOT NULL REFERENCES ingestion_runs(id),
            source VARCHAR(200) NOT NULL,
            chunk_index INTEGER NOT NULL,
            content TEXT NOT NULL,
            content_sha256 VARCHAR(64) NOT NULL,
            suspicious BOOLEAN NOT NULL DEFAULT FALSE,
            metadata JSONB NOT NULL DEFAULT '{{}}'::jsonb,
            embedding vector({EMBEDDING_DIM}) NOT NULL,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            UNIQUE (tenant_id, source, chunk_index, run_id)
        )
        """
    )
    op.execute("CREATE INDEX IF NOT EXISTS ix_document_chunks_tenant ON document_chunks (tenant_id)")
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_document_chunks_embedding ON document_chunks "
        "USING hnsw (embedding vector_cosine_ops)"
    )


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS document_chunks")
