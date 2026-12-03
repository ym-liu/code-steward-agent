"""Classification: language, confidence, reasons, sensitive reason.

Revision ID: 0002
Revises: 0001
"""

import sqlalchemy as sa
from alembic import op

revision = "0002"
down_revision = "0001"


def upgrade() -> None:
    # Existing artifacts have classifier_version 0, so the next scan classifies them
    with op.batch_alter_table("artifacts") as batch:
        batch.add_column(sa.Column("language", sa.Text(), nullable=True))
        batch.add_column(sa.Column("confidence", sa.REAL(), nullable=False, server_default="0"))
        batch.add_column(sa.Column("reasons", sa.Text(), nullable=False, server_default="[]"))
        batch.add_column(sa.Column("sensitive_reason", sa.Text(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("artifacts") as batch:
        batch.drop_column("sensitive_reason")
        batch.drop_column("reasons")
        batch.drop_column("confidence")
        batch.drop_column("language")
