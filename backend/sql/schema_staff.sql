-- Staff sign-in: staff use the same sign-in page as customers.
-- Run once in pgAdmin on the supportdesk database (as the admin user, not support_app).
--
-- 1. Every account gets a role: 'customer' or 'emp' (staff). New sign-ups are always 'customer'.
--    Only an admin can make someone staff, with the UPDATE at the bottom of this file.
--    For this project one staff account is enough.
-- 2. A staff sign-in makes a one-time 'staff_login' token (valid 2 minutes) that carries
--    the person from the sign-in page (port 8502) to the staff page (port 8501).

BEGIN;

ALTER TABLE account_table ADD COLUMN IF NOT EXISTS account_role TEXT NOT NULL DEFAULT 'customer';
ALTER TABLE account_table DROP CONSTRAINT IF EXISTS account_table_role_check;
UPDATE account_table SET account_role = 'emp' WHERE account_role = 'staff';   -- from the first version
ALTER TABLE account_table ADD CONSTRAINT account_table_role_check
    CHECK (account_role IN ('customer', 'emp'));

ALTER TABLE token_table DROP CONSTRAINT IF EXISTS token_table_purpose_check;
ALTER TABLE token_table ADD CONSTRAINT token_table_purpose_check
    CHECK (purpose IN ('verify', 'reset', 'staff_login'));

COMMIT;

-- Make the staff member (first create the account on the customer page and confirm the e-mail):
-- UPDATE account_table SET account_role = 'emp' WHERE lower(account_email) = 'staff.name@gmail.com';
--
-- Remove staff access:
-- UPDATE account_table SET account_role = 'customer' WHERE lower(account_email) = 'staff.name@gmail.com';
--
-- See who is staff:
-- SELECT account_name, account_email FROM account_table WHERE account_role = 'emp';
