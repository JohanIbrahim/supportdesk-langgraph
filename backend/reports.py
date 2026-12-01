"""Customer reports in PostgreSQL: save what a customer sent, keep its status up to date, list them for staff."""
import os

from backend.db import sql

TIMEZONE = os.environ.get("TIMEZONE", "Asia/Kuala_Lumpur")   # "today" and "yesterday" are Malaysia days
PENDING = ("waiting_review", "received")   # staff still have to act: approve the AI draft, or reply by hand
DONE = ("answered", "asked_to_verify", "escalated")   # finished: reply sent, details requested, or handed to a team lead

STATUS_LABELS = {
    "waiting_review": "🟠 Waiting for review",
    "received": "⚪ Received",
    "asked_to_verify": "🔵 Asked to verify",
    "answered": "🟢 Answered",
    "escalated": "🔴 Escalated",
}


# Work out the report status from the case
def status_of(values: dict, review: dict | None) -> str:
    if review:
        return "waiting_review"
    if values.get("decision") == "rejected":
        return "escalated"
    if values.get("decision") == "need_info":
        return "asked_to_verify"
    if values.get("delivery"):
        return "answered"
    return "received"


# Save a new report from the customer page. ai_used=False: AI was off, so staff answer it by hand.
def save_report(report_id: str, user: dict, message: str, values: dict, review: dict | None,
                ai_used: bool = True) -> None:
    sql(
        """
        INSERT INTO report_table
            (report_id, account_id, customer_name, customer_email, message, category, urgency,
             status, decision, final_reply, ai_used)
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
        """,
        (report_id, user["account_id"], user["account_name"], user["account_email"], message,
         values.get("category"), values.get("urgency"), status_of(values, review),
         values.get("decision"), values.get("final_reply"), ai_used)
    )


# Staff typed and sent the reply themselves (reports where the AI was not used)
def save_staff_reply(report_id: str, reply: str) -> None:
    sql(
        """
        UPDATE report_table
        SET status = 'answered', decision = 'staff_reply', final_reply = %s, updated_at = now()
        WHERE report_id = %s
        """,
        (reply, report_id)
    )


# One customer's own reports, newest first (for the My requests tab)
def for_account(account_id: int) -> list[dict]:
    return sql("SELECT * FROM report_table WHERE account_id = %s ORDER BY created_at DESC", (account_id,))


# Update a report after staff approve or reject it (does nothing for staff test tickets)
def update_report(report_id: str, values: dict, review: dict | None) -> None:
    sql(
        """
        UPDATE report_table
        SET status = %s, decision = %s, final_reply = %s, updated_at = now()
        WHERE report_id = %s
        """,
        (status_of(values, review), values.get("decision"), values.get("final_reply"), report_id)
    )


# Reports for the staff page, newest first. status=None means all of them.
def list_reports(status: str | None = None, limit: int = 200) -> list[dict]:
    if status:
        return sql(
            "SELECT * FROM report_table WHERE status = %s ORDER BY created_at DESC LIMIT %s",
            (status, limit)
        )
    return sql("SELECT * FROM report_table ORDER BY created_at DESC LIMIT %s", (limit,))


# How many reports have each status (for the counters on the staff page)
def count_by_status() -> dict:
    rows = sql("SELECT status, count(*) AS total FROM report_table GROUP BY status")
    return {row["status"]: row["total"] for row in rows}


def get_report(report_id: str) -> dict | None:
    rows = sql("SELECT * FROM report_table WHERE report_id = %s", (report_id,))
    return rows[0] if rows else None


# Reports staff still have to act on, oldest first (for the Pending approval tab)
def pending_reports() -> list[dict]:
    return sql("SELECT * FROM report_table WHERE status = ANY(%s) ORDER BY created_at", (list(PENDING),))


# Numbers for the dashboard. A job counts as completed on the day it was answered, sent back to the
# customer to verify, or escalated.
def work_summary() -> dict:
    return sql(
        """
        WITH d AS (SELECT (now() AT TIME ZONE %(tz)s)::date AS today),
        r AS (
            SELECT status,
                   (created_at AT TIME ZONE %(tz)s)::date AS created_day,
                   (updated_at AT TIME ZONE %(tz)s)::date AS updated_day
            FROM report_table
        )
        SELECT
            count(*) FILTER (WHERE status = ANY(%(done)s) AND updated_day = today)          AS done_today,
            count(*) FILTER (WHERE status = ANY(%(done)s) AND updated_day = today - 1)      AS done_yesterday,
            count(*) FILTER (WHERE status = ANY(%(done)s) AND updated_day > today - 7)      AS done_week,
            count(*) FILTER (WHERE status = ANY(%(pending)s))                               AS pending_now,
            count(*) FILTER (WHERE status = ANY(%(pending)s) AND created_day = today)       AS pending_new_today,
            count(*) FILTER (WHERE status = ANY(%(pending)s) AND created_day < today)       AS pending_older
        FROM r, d
        """,
        {"tz": TIMEZONE, "done": list(DONE), "pending": list(PENDING)},
    )[0]


# Completed jobs for each of the last 7 days (for the dashboard chart)
def done_per_day() -> list[dict]:
    return sql(
        """
        WITH days AS (
            SELECT generate_series((now() AT TIME ZONE %(tz)s)::date - 6,
                                   (now() AT TIME ZONE %(tz)s)::date, interval '1 day')::date AS day
        )
        SELECT days.day,
               count(r.report_id) FILTER (WHERE r.status = 'answered')        AS answered,
               count(r.report_id) FILTER (WHERE r.status = 'asked_to_verify') AS asked_to_verify,
               count(r.report_id) FILTER (WHERE r.status = 'escalated')       AS escalated
        FROM days
        LEFT JOIN report_table r
               ON r.status = ANY(%(done)s) AND (r.updated_at AT TIME ZONE %(tz)s)::date = days.day
        GROUP BY days.day ORDER BY days.day
        """,
        {"tz": TIMEZONE, "done": list(DONE)},
    )
