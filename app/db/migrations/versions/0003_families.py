"""Families: file name and fingerprint, indexes to find copies.

Revision ID: 0003
Revises: 0002
"""

from pathlib import Path

import sqlalchemy as sa
from alembic import op

revision = "0003"
down_revision = "0002"


def upgrade() -> None:
    # Fingerprints fill in at the next scan: CLASSIFIER_VERSION went up, so every artifact is classified again
    with op.batch_alter_table("artifacts") as batch:
        batch.add_column(sa.Column("name", sa.Text(), nullable=False, server_default=""))
        batch.add_column(sa.Column("fingerprint", sa.Integer(), nullable=True))

    connection = op.get_bind()
    rows = connection.execute(sa.text("SELECT id, relative_path FROM artifacts")).all()
    for artifact_id, relative_path in rows:
        name = Path(relative_path).name.lower()
        connection.execute(
            sa.text("UPDATE artifacts SET name = :name WHERE id = :id"), {"name": name, "id": artifact_id}
        )

    op.create_index("ix_artifacts_name", "artifacts", ["name"])
    op.create_index("ix_artifacts_hash", "artifacts", ["hash"])


def downgrade() -> None:
    op.drop_index("ix_artifacts_hash", "artifacts")
    op.drop_index("ix_artifacts_name", "artifacts")
    with op.batch_alter_table("artifacts") as batch:
        batch.drop_column("fingerprint")
        batch.drop_column("name")
