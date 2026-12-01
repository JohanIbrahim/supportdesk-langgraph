-- Privacy records (ideas from the CR3 Case 1 reference). Run AFTER schema.sql and schema_accounts.sql,
-- as admin, in the pgAdmin Query Tool. Re-runnable.
--
-- notice_table:     the exact wording of each privacy-notice version (prove what a person agreed to)
-- access_log_table: account activity (created, verified, log in, reset, download, delete) for security checks
-- purge_old_logs(): now also clears the access log and old link tokens

BEGIN;

DROP TABLE IF EXISTS access_log_table;
DROP TABLE IF EXISTS notice_table;

-- One row per notice version. The version is a fingerprint of the wording, so any change makes a new one.
CREATE TABLE notice_table (
    version    TEXT PRIMARY KEY,
    body       TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- Who did what to their account, and when. E-mail kept as a hash only.
CREATE TABLE access_log_table (
    log_id     SERIAL PRIMARY KEY,
    email_hash TEXT NOT NULL,
    event      TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX access_log_table_lookup ON access_log_table (email_hash, created_at);

-- Retention: delete logs older than keep_days, and link tokens that expired more than a day ago.
CREATE OR REPLACE FUNCTION purge_old_logs(keep_days INTEGER) RETURNS VOID AS $$
    DELETE FROM verification_table WHERE created_at < now() - make_interval(days => keep_days);
    DELETE FROM consent_table      WHERE created_at < now() - make_interval(days => keep_days);
    DELETE FROM access_log_table   WHERE created_at < now() - make_interval(days => keep_days);
    DELETE FROM token_table        WHERE expires_at < now() - interval '1 day';
$$ LANGUAGE sql SECURITY DEFINER SET search_path = public;

GRANT SELECT, INSERT ON notice_table TO support_app;
GRANT SELECT, INSERT ON access_log_table TO support_app;
GRANT USAGE ON SEQUENCE access_log_table_log_id_seq TO support_app;
-- "Download my data" reads the customer's own consent records
GRANT SELECT ON consent_table TO support_app;

COMMIT;
