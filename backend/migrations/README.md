# Backend database migrations

Install the migration tool with `pip install -r backend/requirements-migrations.txt`.
Set `DATABASE_URL`, then run `python -m alembic upgrade head` from the repository root.

The bootstrap revision creates any missing ORM tables and leaves existing tables
untouched. It is intentionally not reversible; back up the database before
replacing a bootstrapped schema. Later revisions should make targeted schema
changes in `backend/migrations/versions/`.

## Revision 0005 — tenancy and audit

`20261206_0005_tenancy_and_audit.py` adds a `tenant_id` column and index to every
existing table, and creates `audit_events` and `agent_decisions`.

### One manual follow-up for existing databases

The ORM now scopes these UNIQUE constraints by tenant, because two companies must
be able to hold the same resume file or the same applicant id without colliding.
Rewriting a UNIQUE constraint rebuilds the table, which is unsafe to run
unattended against production, so it is left as a manual step. Fresh installs get
the correct constraints from the bootstrap and need nothing.

Apply during a maintenance window (PostgreSQL):

```sql
-- candidate_profiles: a resume or applicant id is unique per tenant, not globally
ALTER TABLE candidate_profiles
  DROP CONSTRAINT IF EXISTS uq_candidate_profile_source_applicant;
ALTER TABLE candidate_profiles
  ADD CONSTRAINT uq_candidate_profile_source_applicant
  UNIQUE (tenant_id, source, applicant_id);

ALTER TABLE candidate_profiles
  DROP CONSTRAINT IF EXISTS uq_candidate_profile_resume_sha256;
ALTER TABLE candidate_profiles
  ADD CONSTRAINT uq_candidate_profile_resume_sha256
  UNIQUE (tenant_id, resume_sha256);

-- candidate_applications: same reasoning
ALTER TABLE candidate_applications
  DROP CONSTRAINT IF EXISTS uq_application_scope_resume;
ALTER TABLE candidate_applications
  ADD CONSTRAINT uq_application_scope_resume
  UNIQUE (tenant_id, application_scope, resume_sha256);

ALTER TABLE candidate_applications
  DROP CONSTRAINT IF EXISTS uq_application_scope_source_applicant;
ALTER TABLE candidate_applications
  ADD CONSTRAINT uq_application_scope_source_applicant
  UNIQUE (tenant_id, application_scope, source, applicant_id);

DROP INDEX IF EXISTS uq_application_scope_source_reference;
CREATE UNIQUE INDEX uq_application_scope_source_reference
  ON candidate_applications (tenant_id, application_scope, source, source_reference)
  WHERE source_reference IS NOT NULL;

-- scheduled_meetings: idempotency keys are per tenant
ALTER TABLE scheduled_meetings
  DROP CONSTRAINT IF EXISTS uq_scheduled_meeting_idempotency;
ALTER TABLE scheduled_meetings
  ADD CONSTRAINT uq_scheduled_meeting_idempotency
  UNIQUE (tenant_id, idempotency_key);
```

### Verifying the result

Every table must have the column, and no table may be missing it:

```sql
SELECT table_name FROM information_schema.columns
WHERE column_name = 'tenant_id' AND table_schema = 'public'
ORDER BY table_name;
```
