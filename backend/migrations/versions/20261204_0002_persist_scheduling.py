"""Persist approved interview scheduling and idempotency keys.

Revision ID: 20261204_0002
Revises: 20261204_0001
"""
from alembic import context, op
import sqlalchemy as sa
from sqlalchemy import inspect

from models.scheduled_meeting import ScheduledMeeting

revision = "20261204_0002"
down_revision = "20261204_0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    if context.is_offline_mode():
        ScheduledMeeting.__table__.create(bind=bind, checkfirst=False)
        return

    existing_columns = {column["name"] for column in inspect(bind).get_columns("interviews")}
    new_columns = (
        sa.Column("hr_decision", sa.String(20), nullable=False, server_default="pending"),
        sa.Column("hr_decision_note", sa.Text(), nullable=True),
        sa.Column("hr_decided_by", sa.String(255), nullable=True),
        sa.Column("hr_decided_at", sa.DateTime(timezone=True), nullable=True),
    )
    for column in new_columns:
        if column.name not in existing_columns:
            op.add_column("interviews", column)
    ScheduledMeeting.__table__.create(bind=bind, checkfirst=True)


def downgrade() -> None:
    ScheduledMeeting.__table__.drop(bind=op.get_bind(), checkfirst=True)
