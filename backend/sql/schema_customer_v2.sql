-- Customer app v2: separate AI consent, and reports that staff answer by hand when AI is off.
-- Run AFTER the other SQL files, as admin, in the pgAdmin Query Tool. Re-runnable. Keeps existing data.

BEGIN;

-- What each consent row is for. Rows are only ever added, never changed, so the history is kept:
--   account           agreed to the privacy notice when creating the account
--   ai_chat           turned the AI on
--   ai_chat_withdrawn withdrew consent for the AI (PDPA s.38). The newest ai_* row is the current choice.
ALTER TABLE consent_table ADD COLUMN IF NOT EXISTS purpose TEXT NOT NULL DEFAULT 'account';
ALTER TABLE consent_table DROP CONSTRAINT IF EXISTS consent_table_purpose_check;
ALTER TABLE consent_table ADD CONSTRAINT consent_table_purpose_check
    CHECK (purpose IN ('account', 'ai_chat', 'ai_chat_withdrawn'));
CREATE INDEX IF NOT EXISTS consent_table_lookup ON consent_table (thread_id, purpose);

-- Was the AI used for this report? false = the customer had AI off, so staff reply by hand.
ALTER TABLE report_table ADD COLUMN IF NOT EXISTS ai_used BOOLEAN NOT NULL DEFAULT true;

COMMIT;
