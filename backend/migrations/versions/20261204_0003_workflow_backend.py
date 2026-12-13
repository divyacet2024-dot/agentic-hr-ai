"""Add workflow activity, hashed intake keys, and waiting-list state.

Revision ID: 20261204_0003
Revises: 20261204_0002
"""
from alembic import context, op
import sqlalchemy as sa
from sqlalchemy import inspect

revision = "20261204_0003"
down_revision = "20261204_0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    if context.is_offline_mode():
        # Offline bootstrap emits current ORM metadata, including these tables.
        return
    inspector = inspect(bind)
    existing_tables = set(inspector.get_table_names())
    if "candidate_recruitments" in existing_tables:
        constraints = inspector.get_check_constraints("candidate_recruitments")
        constraint = next((item for item in constraints if item.get("name") == "ck_candidate_recruitment_status"), None)
        if constraint and "waiting_list" not in (constraint.get("sqltext") or ""):
            with op.batch_alter_table("candidate_recruitments") as batch:
                batch.drop_constraint("ck_candidate_recruitment_status", type_="check")
                batch.create_check_constraint(
                    "ck_candidate_recruitment_status",
                    "status IN ('shortlisted', 'waiting_list', 'interview_pending', "
                    "'interview_scheduled', 'interviewed', 'selected', 'rejected', 'withdrawn')",
                )

    if "intake_api_keys" not in existing_tables:
        op.create_table(
            "intake_api_keys",
            sa.Column("key_id", sa.String(length=36), primary_key=True),
            sa.Column("owner_id", sa.String(length=255), nullable=False),
            sa.Column("key_hash", sa.String(length=64), nullable=False, unique=True),
            sa.Column("key_prefix", sa.String(length=16), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        )
        op.create_index("ix_intake_api_keys_owner_active", "intake_api_keys", ["owner_id", "revoked_at"])

    if "workflow_activity" not in existing_tables:
        op.create_table(
            "workflow_activity",
            sa.Column("event_id", sa.String(length=36), primary_key=True),
            sa.Column("event_type", sa.String(length=80), nullable=False),
            sa.Column("actor_id", sa.String(length=255), nullable=True),
            sa.Column("requirement_id", sa.String(length=36), sa.ForeignKey("hiring_requirements.requirement_id"), nullable=True),
            sa.Column("application_id", sa.String(length=36), sa.ForeignKey("candidate_applications.application_id"), nullable=True),
            sa.Column("candidate_profile_id", sa.String(length=36), sa.ForeignKey("candidate_profiles.profile_id"), nullable=True),
            sa.Column("interview_id", sa.String(length=36), sa.ForeignKey("interviews.interview_id"), nullable=True),
            sa.Column("previous_status", sa.String(length=40), nullable=True),
            sa.Column("new_status", sa.String(length=40), nullable=True),
            sa.Column("details", sa.JSON(), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        )
        op.create_index("ix_workflow_activity_created", "workflow_activity", ["created_at"])


def downgrade() -> None:
    bind = op.get_bind()
    if context.is_offline_mode():
        op.drop_table("workflow_activity")
        op.drop_table("intake_api_keys")
        return
    existing_tables = set(inspect(bind).get_table_names())
    if "workflow_activity" in existing_tables:
        op.drop_table("workflow_activity")
    if "intake_api_keys" in existing_tables:
        op.drop_table("intake_api_keys")
    if "candidate_recruitments" in existing_tables:
        with op.batch_alter_table("candidate_recruitments") as batch:
            batch.drop_constraint("ck_candidate_recruitment_status", type_="check")
            batch.create_check_constraint(
                "ck_candidate_recruitment_status",
                "status IN ('shortlisted', 'interview_pending', 'interview_scheduled', "
                "'interviewed', 'selected', 'rejected', 'withdrawn')",
            )
