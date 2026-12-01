"""Create the test accounts and sample orders for local testing:

    python -m backend.seed

- Test Customer  customer@example.test / Customer-Test-2026   (verified, privacy notice and AI accepted, 6 orders)
- Test Staff     staff@example.test    / Staff-Test-2026      (role 'emp': opens the Staff desk)

Safe to run again: it updates the same accounts and orders instead of adding copies.
It needs a PostgreSQL admin login (normally "postgres"), because the app's own role may not add customers or orders.
Set DB_ADMIN_USER / DB_ADMIN_PASSWORD, or type them when asked.

WARNING: these accounts are for local testing only. Delete them before any real use.
"""
import getpass
import os
from datetime import date, timedelta

import psycopg
from dotenv import load_dotenv

from backend import accounts, privacy
from backend.db import log_consent

load_dotenv()

SEED_ACCOUNTS = [
    {"name": "Test Customer", "email": "customer@example.test", "password": "Customer-Test-2026", "role": "customer"},
    {"name": "Test Staff", "email": "staff@example.test", "password": "Staff-Test-2026", "role": "emp"},
]

# order id, item, amount (RM), status, ordered (days ago), delivered (days ago), tracking number
SEED_ORDERS = [
    ("RG-9001", "Noise-cancelling Headphones", 299.00, "delivered", 10, 5, None),       # refund above RM 100
    ("RG-9002", "Wireless Mouse", 49.00, "delivered", 9, 4, None),                      # refund the agent may approve
    ("RG-9003", "USB-C Hub", 129.00, "shipped", 3, None, "MYPOST-77310"),              # on the way
    ("RG-9004", "Laptop Stand", 55.00, "processing", 1, None, None),                    # not shipped yet
    ("RG-9005", "Wireless Keyboard", 89.00, "delivered", 45, 40, None),                 # outside the return window
    ("RG-9006", "Webcam", 65.00, "delivered", 5, 2, "MYPOST-80412"),                    # "delivered but not received"
]


def admin_connection():
    user = os.environ.get("DB_ADMIN_USER") or input("PostgreSQL admin user [postgres]: ").strip() or "postgres"
    password = os.environ.get("DB_ADMIN_PASSWORD") or getpass.getpass(f"Password for PostgreSQL user {user}: ")
    return psycopg.connect(host=os.environ["DB_HOST"], port=os.environ["DB_PORT"], dbname=os.environ["DB_NAME"],
                           user=user, password=password, autocommit=True)


def upsert_account(conn, person: dict) -> int:
    """Add the account, or bring an existing one back to the seed values (verified, same password and role)."""
    password_hash = accounts.hash_password(person["password"])
    row = conn.execute("SELECT account_id FROM account_table WHERE lower(account_email) = %s",
                       (person["email"],)).fetchone()
    if row:
        conn.execute(
            """UPDATE account_table SET account_name = %s, password_hash = %s, account_role = %s,
                      verified_at = COALESCE(verified_at, now()) WHERE account_id = %s""",
            (person["name"], password_hash, person["role"], row[0]))
        return row[0]
    return conn.execute(
        """INSERT INTO account_table (account_name, account_email, password_hash, account_role, verified_at)
           VALUES (%s, %s, %s, %s, now()) RETURNING account_id""",
        (person["name"], person["email"], password_hash, person["role"])).fetchone()[0]


def upsert_orders(conn, name: str, email: str) -> None:
    row = conn.execute("SELECT customer_id FROM customer_table WHERE lower(customer_email) = %s ORDER BY customer_id",
                       (email,)).fetchone()
    customer_id = row[0] if row else conn.execute(
        "INSERT INTO customer_table (customer_name, customer_email) VALUES (%s, %s) RETURNING customer_id",
        (name, email)).fetchone()[0]
    today = date.today()
    for order_id, item, amount, status, ordered, delivered, tracking in SEED_ORDERS:
        # Dates are set again on every run, so "delivered 5 days ago" stays true for the evaluation
        conn.execute(
            """INSERT INTO order_table (order_id, customer_id, order_item, order_amount_rm, order_status,
                                        ordered_at, delivered_at, tracking_number)
               VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
               ON CONFLICT (order_id) DO UPDATE SET customer_id = EXCLUDED.customer_id,
                   order_item = EXCLUDED.order_item, order_amount_rm = EXCLUDED.order_amount_rm,
                   order_status = EXCLUDED.order_status, ordered_at = EXCLUDED.ordered_at,
                   delivered_at = EXCLUDED.delivered_at, tracking_number = EXCLUDED.tracking_number""",
            (order_id, customer_id, item, amount, status, today - timedelta(days=ordered),
             today - timedelta(days=delivered) if delivered is not None else None, tracking))


def main() -> None:
    with admin_connection() as conn:
        for person in SEED_ACCOUNTS:
            account_id = upsert_account(conn, person)
            if person["role"] == "customer":
                upsert_orders(conn, person["name"], person["email"])
                # The customer accepted the privacy notice and turned the AI on, like a real sign-up
                thread = f"account-{account_id}"
                agreed = conn.execute("SELECT 1 FROM consent_table WHERE thread_id = %s AND purpose = 'account'",
                                      (thread,)).fetchone()
                if not agreed:
                    log_consent(thread, person["email"], privacy.save_notice())
                if not privacy.ai_consent(account_id):
                    privacy.set_ai_consent(account_id, person["email"], True)
            print(f"  {person['role']:<9} {person['email']:<24} password: {person['password']}")
    print(f"  orders    {', '.join(o[0] for o in SEED_ORDERS)} for customer@example.test")
    print("\nDone. These accounts are for local testing only: delete them before any real use.")


if __name__ == "__main__":
    main()
