-- 017: the Word and Excel files made for a user, by the chat or on the Documents page
-- (backend/documents.py). Not the table "documents", which holds the handbooks.
CREATE TABLE user_files (
    id         uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id    bigint NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    kind       text NOT NULL,
    title      text NOT NULL,
    details    text NOT NULL,                   -- one short line, such as "7 questions"
    filename   text NOT NULL,
    media_type text NOT NULL,
    content    bytea NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX user_files_user ON user_files (user_id, created_at DESC);
