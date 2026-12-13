"""Persist source metadata and connector sync history."""
from alembic import context, op
import sqlalchemy as sa
from sqlalchemy import inspect, text

revision = "20261205_0004"
down_revision = "20261204_0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    if context.is_offline_mode():
        # The offline bootstrap emits current metadata; introspection-based
        # schema changes are already represented there, but data normalization
        # still needs to be present in the generated upgrade script.
        op.execute("UPDATE candidate_applications SET source = 'careers_page' WHERE source IN ('career_site', 'company_webhook')")
        op.execute("UPDATE candidate_applications SET source = 'bulk_upload' WHERE source IN ('hr_bulk_upload', 'bulk_import')")
        op.execute("UPDATE candidate_applications SET source = 'aicte_internship' WHERE source = 'aicte'")
        return
    inspector = inspect(bind)
    tables = set(inspector.get_table_names())
    if "candidate_applications" in tables:
        columns = {column["name"] for column in inspector.get_columns("candidate_applications")}
        if "source_reference" not in columns:
            op.add_column("candidate_applications", sa.Column("source_reference", sa.String(512), nullable=True))
        if "job_role" not in columns:
            op.add_column("candidate_applications", sa.Column("job_role", sa.String(255), nullable=True))
        if "is_demo" not in columns:
            op.add_column("candidate_applications", sa.Column("is_demo", sa.Boolean(), nullable=False, server_default=sa.false()))
        if "resume_sha256" in columns and "resume_path" in columns:
            with op.batch_alter_table("candidate_applications") as batch:
                batch.alter_column("resume_sha256", existing_type=sa.String(64), nullable=True)
                batch.alter_column("resume_path", existing_type=sa.Text(), nullable=True)
        indexes = {item["name"] for item in inspect(bind).get_indexes("candidate_applications")}
        if "uq_application_scope_source_reference" not in indexes:
            op.create_index(
                "uq_application_scope_source_reference", "candidate_applications",
                ["application_scope", "source", "source_reference"], unique=True,
                postgresql_where=text("source_reference IS NOT NULL"),
                sqlite_where=text("source_reference IS NOT NULL"),
            )
        op.execute("UPDATE candidate_applications SET source = 'careers_page' WHERE source IN ('career_site', 'company_webhook')")
        op.execute("UPDATE candidate_applications SET source = 'bulk_upload' WHERE source IN ('hr_bulk_upload', 'bulk_import')")
        op.execute("UPDATE candidate_applications SET source = 'aicte_internship' WHERE source = 'aicte'")

    from database import Base
    import models  # noqa: F401 - register ORM tables before creating connector state tables
    from models.workflow import ApplicantSourceConnector, ApplicantSourceSyncAudit

    Base.metadata.create_all(bind=bind, tables=[ApplicantSourceConnector.__table__, ApplicantSourceSyncAudit.__table__], checkfirst=True)


def downgrade() -> None:
    bind = op.get_bind()
    if context.is_offline_mode():
        # The bootstrap is intentionally irreversible; offline downgrades cannot
        # inspect a target schema and are therefore not supported here.
        raise RuntimeError("Offline downgrade is not supported for the bootstrap-based schema.")
    tables = set(inspect(bind).get_table_names())
    for table in ("applicant_source_sync_audits", "applicant_source_connectors"):
        if table in tables:
            op.drop_table(table)
    if "candidate_applications" in tables:
        indexes = {item["name"] for item in inspect(bind).get_indexes("candidate_applications")}
        if "uq_application_scope_source_reference" in indexes:
            op.drop_index("uq_application_scope_source_reference", table_name="candidate_applications")
        columns = {column["name"] for column in inspect(bind).get_columns("candidate_applications")}
        with op.batch_alter_table("candidate_applications") as batch:
            for column in ("is_demo", "job_role", "source_reference"):
                if column in columns:
                    batch.drop_column(column)
