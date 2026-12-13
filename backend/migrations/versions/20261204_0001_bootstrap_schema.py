"""Bootstrap application persistence tables.

Revision ID: 20261204_0001
Revises:
"""
from alembic import context, op

from database import Base
import models

revision = "20261204_0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    tables = [
        table for table in Base.metadata.sorted_tables
        if table.name != "scheduled_meetings"
    ]
    Base.metadata.create_all(
        bind=op.get_bind(),
        tables=tables,
        checkfirst=not context.is_offline_mode(),
    )


def downgrade() -> None:
    raise RuntimeError(
        "The bootstrap schema is irreversible. Back up the database before replacing it."
    )
