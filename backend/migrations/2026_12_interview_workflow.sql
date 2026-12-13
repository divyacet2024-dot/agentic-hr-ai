-- Apply once to the configured PostgreSQL database before enabling interviews.
ALTER TABLE hiring_requirements
    ADD COLUMN IF NOT EXISTS created_by_email VARCHAR(320),
    ADD COLUMN IF NOT EXISTS hiring_manager_id VARCHAR(255),
    ADD COLUMN IF NOT EXISTS report_recipients JSON NOT NULL DEFAULT '[]',
    ADD COLUMN IF NOT EXISTS interview_question_count INTEGER NOT NULL DEFAULT 6,
    ADD COLUMN IF NOT EXISTS timezone VARCHAR(100) NOT NULL DEFAULT 'Asia/Kolkata',
    ADD COLUMN IF NOT EXISTS working_hours_start VARCHAR(5) NOT NULL DEFAULT '10:00',
    ADD COLUMN IF NOT EXISTS working_hours_end VARCHAR(5) NOT NULL DEFAULT '18:00';

CREATE TABLE IF NOT EXISTS interviews (
    interview_id VARCHAR(36) PRIMARY KEY,
    requirement_id VARCHAR(36) NOT NULL REFERENCES hiring_requirements(requirement_id),
    candidate_profile_id VARCHAR(36) NOT NULL REFERENCES candidate_profiles(profile_id),
    status VARCHAR(40) NOT NULL DEFAULT 'questions_pending_review',
    question_count INTEGER NOT NULL DEFAULT 6 CHECK (question_count BETWEEN 3 AND 12),
    questions_json JSON NOT NULL DEFAULT '[]',
    answers_json JSON NOT NULL DEFAULT '[]',
    report_json JSON NOT NULL DEFAULT '{}',
    token_hash VARCHAR(64) UNIQUE,
    token_ciphertext TEXT,
    token_expires_at TIMESTAMPTZ,
    consent_status VARCHAR(20) NOT NULL DEFAULT 'pending',
    consent_at TIMESTAMPTZ,
    scheduled_at TIMESTAMPTZ NOT NULL,
    meeting_link VARCHAR(1000),
    current_question_index INTEGER NOT NULL DEFAULT 0,
    current_question_started_at TIMESTAMPTZ,
    created_by VARCHAR(255) NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS ix_interviews_requirement_status ON interviews(requirement_id, status);
CREATE INDEX IF NOT EXISTS ix_interviews_candidate ON interviews(candidate_profile_id);

CREATE TABLE IF NOT EXISTS interview_calendar_events (
    event_id VARCHAR(36) PRIMARY KEY,
    interview_id VARCHAR(36) NOT NULL UNIQUE REFERENCES interviews(interview_id),
    provider VARCHAR(20) NOT NULL,
    external_event_id VARCHAR(255),
    manager_user_id VARCHAR(255),
    starts_at TIMESTAMPTZ NOT NULL,
    ends_at TIMESTAMPTZ NOT NULL,
    meeting_link VARCHAR(1000) NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS interview_outbox (
    message_id VARCHAR(36) PRIMARY KEY,
    interview_id VARCHAR(36) NOT NULL REFERENCES interviews(interview_id),
    idempotency_key VARCHAR(200) NOT NULL UNIQUE,
    message_type VARCHAR(40) NOT NULL,
    recipient VARCHAR(320) NOT NULL,
    status VARCHAR(20) NOT NULL DEFAULT 'pending',
    attempts INTEGER NOT NULL DEFAULT 0,
    last_error TEXT,
    sent_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS ix_interview_outbox_status ON interview_outbox(status, created_at);

CREATE TABLE IF NOT EXISTS interview_audit_logs (
    audit_id VARCHAR(36) PRIMARY KEY,
    interview_id VARCHAR(36) NOT NULL REFERENCES interviews(interview_id),
    actor_user_id VARCHAR(255),
    action VARCHAR(80) NOT NULL,
    recipient VARCHAR(320),
    details_json JSON NOT NULL DEFAULT '{}',
    occurred_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS ix_interview_audit_interview_time ON interview_audit_logs(interview_id, occurred_at);

CREATE TABLE IF NOT EXISTS calendar_oauth_credentials (
    user_id VARCHAR(255) PRIMARY KEY,
    access_token_encrypted TEXT NOT NULL,
    refresh_token_encrypted TEXT NOT NULL,
    expires_at TIMESTAMPTZ NOT NULL,
    scopes JSON NOT NULL DEFAULT '[]',
    updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS calendar_oauth_states (
    state_hash VARCHAR(64) PRIMARY KEY,
    user_id VARCHAR(255) NOT NULL,
    expires_at TIMESTAMPTZ NOT NULL
);
