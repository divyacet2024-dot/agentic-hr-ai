"""Add tenant isolation to every table and create the audit trail.

What this migration does
------------------------
1. Adds ``tenant_id`` (NOT NULL, default ``'default'``) to every existing table
   that lacks it. The server default is kept so rows written by code that has
   not yet been redeployed still land in a valid tenant instead of failing.
2. Adds an ``ix_<table>_tenant_id`` index to every table, because every list
   query filters on it.
3. Creates ``audit_events`` and ``agent_decisions``.
4. Rebuilds ``ix_jobs_slug`` as unique on ``(tenant_id, slug)`` so two
   companies can both have a job with the same slug.

Why ``'default'`` rather than NULL
----------------------------------
Existing rows predate tenancy and genuinely belong to a single-tenant install.
Backfilling them to ``'default'`` keeps them readable while making the column
NOT NULL, which is what prevents a future code path from accidentally inserting
a row that belongs to nobody.

Deliberately NOT automated here
-------------------------------
The legacy globally-unique constraints on ``candidate_profiles`` and
``candidate_applications`` (``uq_candidate_profile_resume_sha256`` and friends)
now include ``tenant_id`` in the ORM. Rewriting a UNIQUE constraint requires
rebuilding the table, which is unsafe to run unattended against a production
PostgreSQL instance mid-deploy. Fresh installs get the correct constraints from
the bootstrap; existing deployments should apply the equivalent DDL in a
maintenance window. The exact statements are in the migration README.
"""
from __future__ import annotations

from alembic import context, op
import sqlalchemy as sa
from sqlalchemy import inspect

revision = "20261206_0005"
down_revision = "20261205_0004"
branch_labels = None
depends_on = None

TENANT_COLUMN = "tenant_id"
DEFAULT_TENANT = "default"
AUDIT_TABLES = ("audit_events", "agent_decisions")


def _register_models() -> None:
    """Import the ORM so ``Base.metadata`` knows every table."""
    from database import Base  # noqa: F401  (imported for side effects)
    import models  # noqa: F401


def _add_tenant_columns() -> None:
    bind = op.get_bind()
    inspector = inspect(bind)
    existing_tables = set(inspector.get_table_names())

    from database import Base

    for table_name in sorted(Base.metadata.tables):
        if table_name not in existing_tables:
            continue

        columns = {column["name"] for column in inspector.get_columns(table_name)}
        if TENANT_COLUMN not in columns:
            op.add_column(
                table_name,
                sa.Column(
                    TENANT_COLUMN,
                    sa.String(36),
                    nullable=False,
                    server_default=DEFAULT_TENANT,
                ),
            )

        index_name = f"ix_{table_name}_tenant_id"
        index_names = {item["name"] for item in inspect(bind).get_indexes(table_name)}
        if index_name not in index_names:
            op.create_index(index_name, table_name, [TENANT_COLUMN])


def _recreate_job_slug_index() -> None:
    """Make the job slug unique per tenant instead of globally."""
    bind = op.get_bind()
    if "jobs" not in set(inspect(bind).get_table_names()):
        return

    index_names = {item["name"] for item in inspect(bind).get_indexes("jobs")}
    if "ix_jobs_slug" in index_names:
        op.drop_index("ix_jobs_slug", table_name="jobs")

    # The pre-tenancy column was declared unique=True, which PostgreSQL and
    # SQLite materialise as an auto-named unique constraint. Drop it when the
    # backend supports it so cross-tenant slugs stop colliding.
    try:
        unique_names = {
            item["name"] for item in inspect(bind).get_unique_constraints("jobs")
        }
        for legacy in ("jobs_slug_key", "uq_jobs_slug"):
            if legacy in unique_names:
                op.drop_constraint(legacy, "jobs", type_="unique")
    except NotImplementedError:  # pragma: no cover - dialect without support
        pass

    op.create_index("ix_jobs_slug", "jobs", [TENANT_COLUMN, "slug"], unique=True)


def _create_audit_tables() -> None:
    bind = op.get_bind()
    from database import Base
    from models.audit import AgentDecision, AuditEvent

    Base.metadata.create_all(
        bind=bind,
        tables=[AuditEvent.__table__, AgentDecision.__table__],
        checkfirst=True,
    )


def upgrade() -> None:
    if context.is_offline_mode():
        # Offline mode cannot introspect. Emit the statements for the tables we
        # know exist in every deployment at this revision.
        for table in (
            "jobs",
            "applications",
            "candidate_profiles",
            "candidate_applications",
            "candidate_shortlists",
            "candidate_recruitments",
            "hiring_requirements",
            "interviews",
            "scheduled_meetings",
            "conversation_messages",
            "internship_applicants",
            "workflow_activity",
        ):
            op.execute(
                f"ALTER TABLE {table} ADD COLUMN {TENANT_COLUMN} "
                f"VARCHAR(36) NOT NULL DEFAULT '{DEFAULT_TENANT}'"
            )
            op.execute(
                f"CREATE INDEX IF NOT EXISTS ix_{table}_{TENANT_COLUMN} "
                f"ON {table} ({TENANT_COLUMN})"
            )
        return

    _register_models()
    _add_tenant_columns()
    _create_audit_tables()
    _recreate_job_slug_index()


def downgrade() -> None:
    if context.is_offline_mode():
        raise RuntimeError("Offline downgrade is not supported for this revision.")

    bind = op.get_bind()
    inspector = inspect(bind)
    existing_tables = set(inspector.get_table_names())

    for table_name in AUDIT_TABLES:
        if table_name in existing_tables:
            op.drop_table(table_name)

    if "jobs" in existing_tables:
        index_names = {item["name"] for item in inspect(bind).get_indexes("jobs")}
        if "ix_jobs_slug" in index_names:
            op.drop_index("ix_jobs_slug", table_name="jobs")
        op.create_index("ix_jobs_slug", "jobs", ["slug"], unique=True)

    _register_models()
    from database import Base

    for table_name in sorted(Base.metadata.tables):
        if table_name not in existing_tables or table_name in AUDIT_TABLES:
            continue
        columns = {column["name"] for column in inspector.get_columns(table_name)}
        if TENANT_COLUMN not in columns:
            continue
        index_name = f"ix_{table_name}_{TENANT_COLUMN}"
        index_names = {item["name"] for item in inspect(bind).get_indexes(table_name)}
        if index_name in index_names:
            op.drop_index(index_name, table_name=table_name)
        op.drop_column(table_name, TENANT_COLUMN)
