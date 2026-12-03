from alembic import context
from sqlalchemy import create_engine

from app.db.rows import Base

# `open_database` passes its connection. The alembic command line uses `sqlalchemy.url` from alembic.ini instead
connection = context.config.attributes.get("connection")


def _run(connection) -> None:
    # Batch mode: SQLite can't change most columns in place, so Alembic copies the table
    context.configure(connection=connection, target_metadata=Base.metadata, render_as_batch=True)
    with context.begin_transaction():
        context.run_migrations()


if connection is not None:
    _run(connection)
else:
    with create_engine(context.config.get_main_option("sqlalchemy.url") or "").connect() as cli_connection:
        _run(cli_connection)
