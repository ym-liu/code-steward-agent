"""File IDs, to find renames.

Revision ID: 0005
Revises: 0004
"""

import sqlalchemy as sa
from alembic import op

revision = "0005"
down_revision = "0004"


def upgrade() -> None:
    # File IDs fill in at the next scan, which saves every artifact once
    with op.batch_alter_table("artifacts") as batch:
        batch.add_column(sa.Column("file_id", sa.Text(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("artifacts") as batch:
        batch.drop_column("file_id")
