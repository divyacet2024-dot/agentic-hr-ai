-- Apply once to the configured PostgreSQL database before enabling career intake.
ALTER TABLE hiring_requirements
    ADD COLUMN IF NOT EXISTS job_description TEXT,
    ADD COLUMN IF NOT EXISTS is_public BOOLEAN NOT NULL DEFAULT FALSE;

ALTER TABLE candidate_profiles
    ADD COLUMN IF NOT EXISTS normalized_email VARCHAR(320),
    ADD COLUMN IF NOT EXISTS applicant_id VARCHAR(255);

WITH canonical_emails AS (
    SELECT profile_id, LOWER(BTRIM(email)) AS normalized_email,
           ROW_NUMBER() OVER (
               PARTITION BY LOWER(BTRIM(email))
               ORDER BY created_at, profile_id
           ) AS identity_order
    FROM candidate_profiles
    WHERE email IS NOT NULL AND BTRIM(email) <> ''
)
UPDATE candidate_profiles AS candidate
SET normalized_email = canonical_emails.normalized_email
FROM canonical_emails
WHERE candidate.profile_id = canonical_emails.profile_id
  AND canonical_emails.identity_order = 1;

DROP INDEX IF EXISTS uq_candidate_profiles_normalized_email;
CREATE INDEX IF NOT EXISTS ix_candidate_profiles_normalized_email
    ON candidate_profiles (normalized_email);

ALTER TABLE candidate_profiles
    DROP CONSTRAINT IF EXISTS uq_candidate_profile_source_reference;
CREATE UNIQUE INDEX IF NOT EXISTS uq_candidate_profile_source_applicant
    ON candidate_profiles (source, applicant_id)
    WHERE applicant_id IS NOT NULL;

CREATE TABLE IF NOT EXISTS candidate_applications (
    application_id VARCHAR(36) PRIMARY KEY,
    requirement_id VARCHAR(36) REFERENCES hiring_requirements(requirement_id),
    application_scope VARCHAR(36) NOT NULL,
    candidate_profile_id VARCHAR(36) REFERENCES candidate_profiles(profile_id),
    applicant_name VARCHAR(255),
    applicant_email VARCHAR(320),
    normalized_email VARCHAR(320),
    applicant_id VARCHAR(255),
    resume_sha256 VARCHAR(64) NOT NULL,
    resume_path TEXT NOT NULL,
    source VARCHAR(40) NOT NULL,
    created_by VARCHAR(255),
    consent_for_ai BOOLEAN NOT NULL DEFAULT FALSE,
    status VARCHAR(32) NOT NULL DEFAULT 'queued',
    match_score DOUBLE PRECISION,
    match_details JSON NOT NULL DEFAULT '{}',
    error_code VARCHAR(80),
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT uq_application_scope_resume UNIQUE (application_scope, resume_sha256),
    CONSTRAINT uq_application_scope_source_applicant UNIQUE (application_scope, source, applicant_id)
);

ALTER TABLE candidate_applications
    ADD COLUMN IF NOT EXISTS applicant_id VARCHAR(255);
ALTER TABLE candidate_applications
    DROP CONSTRAINT IF EXISTS uq_application_scope_email;
CREATE UNIQUE INDEX IF NOT EXISTS uq_application_scope_source_applicant
    ON candidate_applications (application_scope, source, applicant_id)
    WHERE applicant_id IS NOT NULL;
CREATE INDEX IF NOT EXISTS ix_candidate_applications_requirement_status
    ON candidate_applications(requirement_id, status);
CREATE INDEX IF NOT EXISTS ix_candidate_applications_candidate
    ON candidate_applications(candidate_profile_id);
