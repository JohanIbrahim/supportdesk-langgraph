-- Customer reports (run AFTER schema.sql and schema_accounts.sql, as admin, in the pgAdmin Query Tool).
-- Re-runnable. Running it again clears all saved reports.
--
-- report_table: one row per message a customer sends. Staff load the list from here.
-- langgraph schema: LangGraph saves each case here (draft, review step, log), so a case waiting for
--                   review survives a restart. The app creates the tables inside it on first start.

BEGIN;

DROP TABLE IF EXISTS report_table;
DROP SCHEMA IF EXISTS langgraph CASCADE;

-- One row per customer report. The message is stored with IC / card / phone numbers masked.
-- Deleting an account deletes its reports too (PDPA).
CREATE TABLE report_table (
    report_id      TEXT PRIMARY KEY,   -- the LangGraph thread id of the case
    account_id     INTEGER NOT NULL REFERENCES account_table (account_id) ON DELETE CASCADE,
    customer_name  TEXT NOT NULL,
    customer_email TEXT NOT NULL,
    message        TEXT NOT NULL,
    category       TEXT,
    urgency        TEXT,
    status         TEXT NOT NULL DEFAULT 'received'
                   CHECK (status IN ('received', 'waiting_review', 'answered', 'asked_to_verify', 'escalated')),
    decision       TEXT,
    final_reply    TEXT,
    created_at     TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at     TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX report_table_status ON report_table (status, created_at DESC);

GRANT SELECT, INSERT, UPDATE ON report_table TO support_app;

-- A separate schema for LangGraph's own tables, owned by the app role.
-- The app can create tables here, but still cannot create anything in public.
CREATE SCHEMA langgraph AUTHORIZATION support_app;

COMMIT;
