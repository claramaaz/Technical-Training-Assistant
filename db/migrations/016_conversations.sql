-- 016: saved chats, so a learner can reopen a conversation and go on with it (FR-009).
-- A conversation belongs to one user. Deleting it deletes its turns; the question stays in query_log,
-- which has no user (FR-007).
CREATE TABLE conversations (
    id         uuid PRIMARY KEY,                -- made by the browser, so a stopped first question keeps its chat
    user_id    bigint NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    title      text NOT NULL,                   -- the first question, shortened
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX conversations_user ON conversations (user_id, updated_at DESC);

CREATE TABLE conversation_turns (
    id              bigserial PRIMARY KEY,
    conversation_id uuid NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
    message         text NOT NULL,
    data            jsonb NOT NULL,             -- the answer of POST /chat, as the page received it
    created_at      timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX conversation_turns_conversation ON conversation_turns (conversation_id, id);
