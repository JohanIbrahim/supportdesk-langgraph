"""PostgreSQL: give out an order only when the order id and the e-mail belong to the same customer."""
import hashlib
import hmac
import os

import psycopg
from dotenv import load_dotenv
from psycopg.rows import dict_row

load_dotenv()

# Same keys as data/orders.json, so tools.describe_order and tools.greeting still work
ORDER_QUERY = """
    SELECT o.order_id, c.customer_name, c.customer_email,
           o.order_item AS item, o.order_amount_rm::float AS amount_rm, o.order_status AS status,
           CURRENT_DATE - o.ordered_at AS ordered_days_ago,
           CURRENT_DATE - o.delivered_at AS delivered_days_ago,
           o.tracking_number AS tracking
    FROM order_table o JOIN customer_table c USING (customer_id)
"""


# Run one SQL command and return its rows as dicts
def sql(query: str, params: tuple = ()) -> list[dict]:
    with psycopg.connect(
        host=os.environ["DB_HOST"],
        port=os.environ["DB_PORT"],
        dbname=os.environ["DB_NAME"],
        user=os.environ["DB_USER"],
        password=os.environ["DB_PASSWORD"],
        autocommit=True,
    ) as conn:
        cur = conn.cursor(row_factory=dict_row)
        cur.execute(query, params)
        return cur.fetchall() if cur.description else []


# Hash for the logs, so the real e-mail / order id is never stored
def pii_hash(value: str) -> str:
    key = os.environ["PII_HASH_KEY"].encode()
    return hmac.new(key, value.encode(), hashlib.sha256).hexdigest()


# Return (result, order). order is None unless the order id and e-mail match the same customer.
def find_verified_order(order_id: str | None, email: str | None) -> tuple[str, dict | None]:
    order_id = "".join((order_id or "").split()).upper()
    email = (email or "").strip().lower()

    if not email:
        return "missing_info", None

    # No order id: newest order of this e-mail. The reply goes to that same address, so nothing leaks.
    if not order_id:
        rows = sql(ORDER_QUERY + " WHERE lower(c.customer_email) = %s ORDER BY o.ordered_at DESC LIMIT 1", (email,))
        return ("verified_by_email", rows[0]) if rows else ("missing_info", None)

    rows = sql(ORDER_QUERY + " WHERE o.order_id = %s", (order_id,))
    if not rows:
        return "not_found", None
    if rows[0]["customer_email"].lower() != email:
        return "mismatch", None   # another customer's order looks like it does not exist
    return "verified", rows[0]


# Log the identity check (hashes only)
def log_verification(thread_id: str, order_id: str | None, email: str | None, result: str) -> None:
    sql("INSERT INTO verification_table (thread_id, order_id_hash, email_hash, result) VALUES (%s, %s, %s, %s)",
        (thread_id, pii_hash("".join((order_id or "").split()).upper()), pii_hash((email or "").strip().lower()), result))


# Log a consent choice (hash only). purpose: account, ai_chat or ai_chat_withdrawn
def log_consent(thread_id: str, email: str | None, notice_version: str, purpose: str = "account") -> None:
    sql("INSERT INTO consent_table (thread_id, email_hash, notice_version, purpose) VALUES (%s, %s, %s, %s)",
        (thread_id, pii_hash((email or "").strip().lower()), notice_version, purpose))


# All orders of one verified e-mail, newest first (for the My orders tab)
def orders_for_email(email: str) -> list[dict]:
    return sql(ORDER_QUERY + " WHERE lower(c.customer_email) = %s ORDER BY o.ordered_at DESC",
               ((email or "").strip().lower(),))


# Delete logs older than LOG_RETENTION_DAYS
def purge_old_logs() -> None:
    sql("SELECT purge_old_logs(%s)", (int(os.environ.get("LOG_RETENTION_DAYS", "90")),))


if __name__ == "__main__":
    print(find_verified_order("RG-1003", "mei@example.test"))
    print(find_verified_order("RG-1003", "someone@else.test"))
