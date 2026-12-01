-- SupportDesk database: tables, the 5 sample orders, and the app role. Run the whole file in the
-- pgAdmin Query Tool as admin. Re-runnable. Change 'change-me' and put the same password in DB_PASSWORD.
-- PDPA: keep only name, e-mail and orders. Logs keep hashes, never the real e-mail or order id.

BEGIN;

DROP TABLE IF EXISTS consent_table;
DROP TABLE IF EXISTS verification_table;
DROP TABLE IF EXISTS order_table;
DROP TABLE IF EXISTS customer_table;

CREATE TABLE customer_table (
    customer_id    SERIAL PRIMARY KEY,
    customer_name  TEXT NOT NULL,
    customer_email TEXT NOT NULL
);
CREATE UNIQUE INDEX customer_table_email_unique ON customer_table (lower(customer_email));

CREATE TABLE order_table (
    order_id        TEXT PRIMARY KEY,
    customer_id     INTEGER NOT NULL REFERENCES customer_table (customer_id) ON DELETE CASCADE,
    order_item      TEXT NOT NULL,
    order_amount_rm NUMERIC(10, 2) NOT NULL CHECK (order_amount_rm >= 0),
    order_status    TEXT NOT NULL,
    ordered_at      DATE NOT NULL,
    delivered_at    DATE,
    tracking_number TEXT
);

CREATE TABLE verification_table (
    verification_id SERIAL PRIMARY KEY,
    thread_id       TEXT NOT NULL,
    order_id_hash   TEXT,
    email_hash      TEXT,
    result          TEXT NOT NULL,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE consent_table (
    consent_id     SERIAL PRIMARY KEY,
    thread_id      TEXT NOT NULL,
    email_hash     TEXT,
    notice_version TEXT NOT NULL,
    created_at     TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- Retention: delete logs older than keep_days. Runs with the owner's rights, so the app needs no DELETE.
CREATE OR REPLACE FUNCTION purge_old_logs(keep_days INTEGER) RETURNS VOID AS $$
    DELETE FROM verification_table WHERE created_at < now() - make_interval(days => keep_days);
    DELETE FROM consent_table      WHERE created_at < now() - make_interval(days => keep_days);
$$ LANGUAGE sql SECURITY DEFINER SET search_path = public;

-- ---------- Sample data: the 5 orders from data/orders.json, dates counted back from today ----------
INSERT INTO customer_table (customer_id, customer_name, customer_email) VALUES
    (1, 'Aisha Rahman', 'aisha@example.test'),
    (2, 'Daniel Lim',   'daniel@example.test'),
    (3, 'Mei Ling Tan', 'mei@example.test'),
    (4, 'Ravi Kumar',   'ravi@example.test'),
    (5, 'Sara Ahmad',   'sara@example.test');

INSERT INTO order_table VALUES
    ('RG-1001', 1, 'Wireless Keyboard',  89.00, 'delivered',  CURRENT_DATE - 24, CURRENT_DATE - 20, NULL),
    ('RG-1002', 2, '27-inch Monitor',   749.00, 'delivered',  CURRENT_DATE - 13, CURRENT_DATE - 8,  NULL),
    ('RG-1003', 3, 'USB-C Hub',         129.00, 'shipped',    CURRENT_DATE - 4,  NULL, 'MYPOST-55821'),
    ('RG-1004', 4, 'Webcam',             65.00, 'delivered',  CURRENT_DATE - 17, CURRENT_DATE - 12, NULL),
    ('RG-1005', 5, 'Laptop Stand',       55.00, 'processing', CURRENT_DATE - 6,  NULL, NULL);

SELECT setval('customer_table_customer_id_seq', 5);

-- ---------- App role: read orders, write logs, nothing else (security principle) ----------
DO $$ BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'support_app') THEN
        CREATE ROLE support_app LOGIN PASSWORD 'Johan2004.';
    END IF;
END $$;
ALTER ROLE support_app NOSUPERUSER NOBYPASSRLS NOCREATEDB NOCREATEROLE;
ALTER ROLE support_app SET statement_timeout = '5s';

REVOKE CREATE ON SCHEMA public FROM PUBLIC;
GRANT USAGE ON SCHEMA public TO support_app;

GRANT SELECT ON customer_table, order_table TO support_app;
GRANT INSERT ON verification_table, consent_table TO support_app;
GRANT USAGE ON ALL SEQUENCES IN SCHEMA public TO support_app;
GRANT EXECUTE ON FUNCTION purge_old_logs(INTEGER) TO support_app;

COMMIT;
