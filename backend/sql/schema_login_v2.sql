-- Login page update: 6-digit verification codes. Run AFTER schema_accounts.sql, as admin, in pgAdmin.
-- Re-runnable. Keeps existing accounts.

BEGIN;

-- count wrong codes, so a code stops working after 5 tries
ALTER TABLE token_table ADD COLUMN IF NOT EXISTS tries INTEGER NOT NULL DEFAULT 0;

-- allow the new rate-limit event "code_sent" (3 codes an hour per e-mail)
ALTER TABLE auth_event_table DROP CONSTRAINT IF EXISTS auth_event_table_event_check;
ALTER TABLE auth_event_table ADD CONSTRAINT auth_event_table_event_check
    CHECK (event IN ('login_failed', 'reset_requested', 'code_sent'));

COMMIT;
