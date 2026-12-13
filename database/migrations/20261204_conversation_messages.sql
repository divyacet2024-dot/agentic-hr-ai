-- Database-backed memory for the HR assistant.
-- Apply through the deployment migration process before enabling /api/assistant/chat.
CREATE TABLE conversation_messages (
    message_id VARCHAR(36) PRIMARY KEY,
    user_id VARCHAR(255) NOT NULL,
    session_id VARCHAR(128) NOT NULL,
    role VARCHAR(20) NOT NULL,
    content TEXT NOT NULL,
    metadata_json JSON NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE NOT NULL
);

CREATE INDEX ix_conversation_messages_owner_session
    ON conversation_messages (user_id, session_id, created_at);
