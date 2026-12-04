"""Index to find recently deleted artifacts, for renames split over two batches.

Revision ID: 0006
Revises: 0005
"""

from alembic import op

revision = "0006"
down_revision = "0005"


def upgrade() -> None:
    op.create_index("ix_artifacts_status", "artifacts", ["status", "status_changed_at"])


def downgrade() -> None:
    op.drop_index("ix_artifacts_status", "artifacts")
