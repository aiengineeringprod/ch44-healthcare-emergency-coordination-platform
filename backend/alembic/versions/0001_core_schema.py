"""Core operational, workflow, approval, audit and idempotency schema.

The table set is generated from app.db.models so the migration and ORM cannot drift at creation time.
Later revisions use explicit operations.

Revision ID: 0001_core_schema
Revises:
"""

from alembic import op

from app.db.models import Base

revision = "0001_core_schema"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    Base.metadata.create_all(bind=bind)


def downgrade() -> None:
    bind = op.get_bind()
    Base.metadata.drop_all(bind=bind)
