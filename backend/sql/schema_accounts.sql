-- Customer accounts for the chat (option 2). Run AFTER schema.sql, as admin, in the pgAdmin Query Tool.
-- Re-runnable. It does not touch the order tables, so your app password in schema.sql stays the same.
-- PDPA: only name, e-mail and a bcrypt hash of the password. Link tokens and log e-mails are stored as hashes.

BEGIN;

DROP TABLE IF EXISTS auth_event_table;
DROP TABLE IF EXISTS verify_token_table;   -- old name from the first version
DROP TABLE IF EXISTS token_table;
DROP TABLE IF EXISTS account_table;

-- One row per customer account. verified_at stays empty until the e-mail link is clicked.
CREATE TABLE account_table (
    account_id    SERIAL PRIMARY KEY,
    account_name  TEXT NOT NULL,
    account_email TEXT NOT NULL,
    password_hash TEXT NOT NULL,
    verified_at   TIMESTAMPTZ,
    created_at    TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE UNIQUE INDEX account_table_email_unique ON account_table (lower(account_email));

-- One row per e-mailed link (verify account or reset password).
-- Only a SHA-256 hash of the token is kept, it expires, and it works once.
CREATE TABLE token_table (
    token_hash TEXT PRIMARY KEY,
    account_id INTEGER NOT NULL REFERENCES account_table (account_id) ON DELETE CASCADE,
    purpose    TEXT NOT NULL CHECK (purpose IN ('verify', 'reset')),
    expires_at TIMESTAMPTZ NOT NULL,
    used_at    TIMESTAMPTZ
);

-- Failed log-ins and reset requests, for the rate limits. E-mail kept as a hash only.
CREATE TABLE auth_event_table (
    event_id   SERIAL PRIMARY KEY,
    email_hash TEXT NOT NULL,
    event      TEXT NOT NULL CHECK (event IN ('login_failed', 'reset_requested')),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX auth_event_table_lookup ON auth_event_table (email_hash, event, created_at);

-- The app can manage accounts and tokens, and clean up old events.
GRANT SELECT, INSERT, UPDATE, DELETE ON account_table TO support_app;
GRANT SELECT, INSERT, UPDATE ON token_table TO support_app;
GRANT SELECT, INSERT, DELETE ON auth_event_table TO support_app;
GRANT USAGE ON SEQUENCE account_table_account_id_seq, auth_event_table_event_id_seq TO support_app;

COMMIT;
