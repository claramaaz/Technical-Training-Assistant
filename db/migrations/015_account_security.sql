-- 015: profile page, password change and reset by email, two-step login (FR-004, UC-05).
ALTER TABLE users
    ADD COLUMN display_name        text CHECK (char_length(display_name) BETWEEN 1 AND 60),
    ADD COLUMN avatar              bytea,          -- small square JPEG made by the server (backend/account.py)
    ADD COLUMN avatar_updated_at   timestamptz,
    ADD COLUMN password_changed_at timestamptz,
    -- A login token holds this number. Adding 1 ends every session opened before (password change,
    -- reset, "log out everywhere").
    ADD COLUMN session_version     integer NOT NULL DEFAULT 0,
    ADD COLUMN mfa_secret          text,           -- set at the start of the set-up, used once mfa_enabled_at is set
    ADD COLUMN mfa_enabled_at      timestamptz,
    ADD COLUMN mfa_last_step       bigint NOT NULL DEFAULT 0;   -- a code is accepted once only

-- Only SHA-256 hashes are stored: a copy of the database gives no usable link or recovery code.
CREATE TABLE password_resets (
    token_hash text PRIMARY KEY,
    user_id    bigint NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    created_at timestamptz NOT NULL DEFAULT now(),
    expires_at timestamptz NOT NULL
);
CREATE INDEX password_resets_user ON password_resets (user_id);

CREATE TABLE mfa_recovery_codes (
    user_id   bigint NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    code_hash text NOT NULL,
    PRIMARY KEY (user_id, code_hash)
);
