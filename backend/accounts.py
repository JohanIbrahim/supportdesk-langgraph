"""Customer accounts: sign up, e-mail verification, log in, forgot password, delete account.

Passwords are hashed with bcrypt, so a stolen row cannot be turned back into a password.
Accounts are confirmed with a 6-digit e-mail code (5 tries, expires); reset links hold a random token.
Only hashes of codes and tokens are stored, and each works once.
Rate limits: LOGIN_MAX_PER_MINUTE wrong passwords per minute, RESET_MAX_PER_DAY reset e-mails per 24 hours.
"""
import hashlib
import os
import re
import secrets

import bcrypt
from dotenv import load_dotenv

from backend import gmail_tool
from backend.db import pii_hash, sql

load_dotenv()

APP_URL = os.environ.get("APP_URL", "http://localhost:8501")   # the app (reset links point here)
STAFF_ROLE = "emp"        # account_role of staff; customers are "customer"
VERIFY_MINUTES = int(os.environ.get("VERIFY_MINUTES", "30"))
RESET_MINUTES = int(os.environ.get("RESET_MINUTES", "30"))
LOGIN_MAX_PER_MINUTE = int(os.environ.get("LOGIN_MAX_PER_MINUTE", "5"))
RESET_MAX_PER_DAY = int(os.environ.get("RESET_MAX_PER_DAY", "3"))
PASSWORD_MIN_LENGTH = int(os.environ.get("PASSWORD_MIN_LENGTH", "8"))
CODE_TRIES = 5            # wrong 6-digit codes allowed before a new code is needed
CODES_PER_HOUR = 3        # verification codes one e-mail can ask for in an hour

# One e-mail address: name@domain.tld, no spaces, no second address hidden after a comma
EMAIL_FORMAT = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}")


class AccountError(Exception):
    """Something the customer must fix. The message is safe to show on screen."""


class EmailExistsError(AccountError):
    """Sign up with an e-mail that already has an account: the page offers log in and reset password."""


# Hash password during sign up / reset
def hash_password(plain: str) -> str:
    return bcrypt.hashpw(plain.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")


# Check password during log in
def check_password(plain: str, hashed: str) -> bool:
    try:
        return bcrypt.checkpw(plain.encode("utf-8"), hashed.encode("utf-8"))
    except ValueError:
        return False


# Password rules for sign up and reset
def check_new_password(password: str) -> None:
    if len(password) < PASSWORD_MIN_LENGTH:
        raise AccountError(f"Your password must be at least {PASSWORD_MIN_LENGTH} characters long.")
    if len(password.encode("utf-8")) > 72:
        raise AccountError("Your password is too long. Please use a shorter password.")


# ---------- Rate limits ----------

def count_events(email: str, event: str, minutes: int) -> int:
    rows = sql(
        """
        SELECT count(*) AS total FROM auth_event_table
        WHERE email_hash = %s AND event = %s AND created_at > now() - make_interval(mins => %s)
        """,
        (pii_hash(email), event, minutes)
    )
    return rows[0]["total"]


def add_event(email: str, event: str) -> None:
    sql("INSERT INTO auth_event_table (email_hash, event) VALUES (%s, %s)", (pii_hash(email), event))
    sql("DELETE FROM auth_event_table WHERE created_at < now() - interval '1 day'")   # keep 24 hours only


# ---------- Access log (from the Case 1 reference: who did what, for security checks) ----------

def log_event(email: str, event: str) -> None:
    sql("INSERT INTO access_log_table (email_hash, event) VALUES (%s, %s)", (pii_hash(email.strip().lower()), event))


# ---------- E-mailed links ----------

# Make a one-time link token. Only its hash goes into the database.
def new_token(account_id: int, purpose: str, minutes: int) -> str:
    token = secrets.token_urlsafe(32)
    sql(
        """
        INSERT INTO token_table (token_hash, account_id, purpose, expires_at)
        VALUES (%s, %s, %s, now() + make_interval(mins => %s))
        """,
        (hashlib.sha256(token.encode()).hexdigest(), account_id, purpose, minutes)
    )
    return token


# Use a token once. Returns the account id if it is valid, otherwise None.
def use_token(token: str, purpose: str) -> int | None:
    rows = sql(
        """
        UPDATE token_table SET used_at = now()
        WHERE token_hash = %s AND purpose = %s AND used_at IS NULL AND expires_at > now()
        RETURNING account_id
        """,
        (hashlib.sha256(token.encode()).hexdigest(), purpose)
    )
    return rows[0]["account_id"] if rows else None


# ---------- Sign up and verification ----------

# Check the e-mail format before anything is sent or saved
def valid_email(email: str) -> bool:
    return bool(EMAIL_FORMAT.fullmatch((email or "").strip()))


# Is this e-mail already in the system? (checked before any code is sent)
def email_exists(email: str) -> bool:
    return bool(sql("SELECT 1 FROM account_table WHERE lower(account_email) = %s", (email.strip().lower(),)))

# Create the account (not verified yet). Returns the new account id.
def create_account(name: str, email: str, password: str) -> int:
    name, email = name.strip(), email.strip().lower()

    if not name:
        raise AccountError("Please enter your full name.")
    if not valid_email(email):
        raise AccountError("Please enter a valid email address (for example, name@gmail.com).")
    if email_exists(email):
        raise EmailExistsError("An account with this email address already exists. Please sign in.")
    check_new_password(password)

    rows = sql(
        """
        INSERT INTO account_table (account_name, account_email, password_hash)
        VALUES (%s, %s, %s)
        RETURNING account_id
        """,
        (name, email, hash_password(password))
    )
    log_event(email, "account_created")
    return rows[0]["account_id"]


# Keyed fingerprint of a 6-digit code for one account (a plain hash of 6 digits would be easy to guess)
def code_hash(account_id: int, code: str) -> str:
    return pii_hash(f"{account_id}:{code}")


# E-mail a 6-digit code that confirms the account. A new code cancels the old one.
def send_verification_code(account_id: int, email: str, name: str) -> None:
    if count_events(email, "code_sent", 60) >= CODES_PER_HOUR:
        raise AccountError(f"You have reached the limit of {CODES_PER_HOUR} verification codes per hour. Please try again later.")

    code = f"{secrets.randbelow(10**6):06d}"
    sql("UPDATE token_table SET used_at = now() WHERE account_id = %s AND purpose = 'verify' AND used_at IS NULL",
        (account_id,))
    sql(
        """
        INSERT INTO token_table (token_hash, account_id, purpose, expires_at)
        VALUES (%s, %s, 'verify', now() + make_interval(mins => %s))
        """,
        (code_hash(account_id, code), account_id, VERIFY_MINUTES)
    )
    add_event(email, "code_sent")

    gmail_tool.send_email(
        email,
        "Your Riverside Gadgets verification code",
        f"Dear {name},\n\n"
        f"Thank you for creating a Riverside Gadgets account. Your verification code is: {code}\n\n"
        f"This code can be used once and is valid for {VERIFY_MINUTES} minutes. For your security, please do not "
        "share it with anyone.\n\n"
        "If you did not request this account, please disregard this email.\n\n"
        "Kind regards,\nRiverside Gadgets Customer Support"
    )


# Check the 6-digit code. Returns the account (now verified) or raises AccountError.
def verify_code(email: str, code: str) -> dict:
    email, code = email.strip().lower(), code.strip()
    rows = sql(
        """
        SELECT a.account_id, a.account_name, a.account_email, a.account_role, t.token_hash, t.tries
        FROM account_table a
        JOIN token_table t ON t.account_id = a.account_id
        WHERE lower(a.account_email) = %s AND a.verified_at IS NULL
          AND t.purpose = 'verify' AND t.used_at IS NULL AND t.expires_at > now()
        ORDER BY t.expires_at DESC LIMIT 1
        """,
        (email,)
    )
    if not rows:
        raise AccountError("This verification code has expired. Please request a new code.")

    row = rows[0]
    if row["tries"] >= CODE_TRIES:
        raise AccountError("Too many incorrect attempts. Please request a new verification code.")

    if not (code.isdigit() and len(code) == 6 and code_hash(row["account_id"], code) == row["token_hash"]):
        sql("UPDATE token_table SET tries = tries + 1 WHERE token_hash = %s", (row["token_hash"],))
        left = CODE_TRIES - row["tries"] - 1
        raise AccountError(f"The code you entered is incorrect. You have {left} attempt(s) remaining." if left
                           else "The code you entered is incorrect. Please request a new verification code.")

    sql("UPDATE token_table SET used_at = now() WHERE token_hash = %s", (row["token_hash"],))
    sql("UPDATE account_table SET verified_at = now() WHERE account_id = %s", (row["account_id"],))
    log_event(email, "email_verified")
    return {"account_id": row["account_id"], "account_name": row["account_name"],
            "account_email": row["account_email"], "account_role": row["account_role"]}


# Find an unverified account so its code can be sent again
def unverified_account(email: str) -> dict | None:
    rows = sql(
        """
        SELECT account_id, account_name, account_email FROM account_table
        WHERE lower(account_email) = %s AND verified_at IS NULL
        """,
        (email.strip().lower(),)
    )
    return rows[0] if rows else None


# ---------- Log in ----------

# Log in with e-mail and password. Only verified accounts can log in.
def log_in(email: str, password: str) -> dict:
    email = email.strip().lower()

    # Rule 5: no more than LOGIN_MAX_PER_MINUTE wrong passwords per minute
    if count_events(email, "login_failed", 1) >= LOGIN_MAX_PER_MINUTE:
        raise AccountError("Too many unsuccessful sign-in attempts. Please wait one minute and try again.")

    rows = sql(
        """
        SELECT account_id, account_name, account_email, password_hash, verified_at, account_role
        FROM account_table WHERE lower(account_email) = %s
        """,
        (email,)
    )

    # Same message for "no account" and "wrong password", so nobody can test which e-mails have accounts
    if not rows or not check_password(password, rows[0]["password_hash"]):
        add_event(email, "login_failed")
        raise AccountError("The email address or password you entered is incorrect.")
    if rows[0]["verified_at"] is None:
        raise AccountError("Please verify your email address first using the 6-digit code we sent you.")

    account = rows[0]
    log_event(email, "logged_in")
    return {"account_id": account["account_id"], "account_name": account["account_name"],
            "account_email": account["account_email"], "account_role": account["account_role"]}


# ---------- Staff ----------
# Staff sign in on the same page as customers; app.py sends them to the Staff page.

# Look up a staff account (checked on every page load, so removing the role takes effect at once)
def staff_account(account_id: int) -> dict | None:
    rows = sql(
        """
        SELECT account_id, account_name, account_email FROM account_table
        WHERE account_id = %s AND account_role = 'emp' AND verified_at IS NOT NULL
        """,
        (account_id,)
    )
    return rows[0] if rows else None


# ---------- Forgot password ----------

# Rule 3, 4, 6: e-mail a reset link (expires in RESET_MINUTES), at most RESET_MAX_PER_DAY a day
def request_password_reset(email: str) -> None:
    email = email.strip().lower()

    if count_events(email, "reset_requested", 24 * 60) >= RESET_MAX_PER_DAY:
        raise AccountError(f"You have reached the limit of {RESET_MAX_PER_DAY} password reset requests per day. Please try again tomorrow.")
    add_event(email, "reset_requested")

    rows = sql(
        "SELECT account_id, account_name FROM account_table WHERE lower(account_email) = %s",
        (email,)
    )
    if not rows:
        return   # no account: send nothing, but the page shows the same message

    token = new_token(rows[0]["account_id"], "reset", RESET_MINUTES)
    gmail_tool.send_email(
        email,
        "Reset your Riverside Gadgets password",
        f"Dear {rows[0]['account_name']},\n\n"
        "We received a request to reset the password for your Riverside Gadgets account. "
        f"Please use the link below to set a new password:\n{APP_URL}/?reset={token}\n\n"
        f"This link can be used once and is valid for {RESET_MINUTES} minutes.\n\n"
        "If you did not make this request, please disregard this email. Your password will remain unchanged.\n\n"
        "Kind regards,\nRiverside Gadgets Customer Support"
    )


# Check a reset link without using it up (so the form can be shown)
def reset_link_ok(token: str) -> bool:
    rows = sql(
        """
        SELECT 1 FROM token_table
        WHERE token_hash = %s AND purpose = 'reset' AND used_at IS NULL AND expires_at > now()
        """,
        (hashlib.sha256(token.encode()).hexdigest(),)
    )
    return bool(rows)


# Set the new password. The link is used up, and other open reset links stop working.
def reset_password(token: str, new_password: str) -> None:
    check_new_password(new_password)

    account_id = use_token(token, "reset")
    if account_id is None:
        raise AccountError("This password reset link has expired or has already been used. Please request a new link.")

    # Clicking the e-mailed link also proves the e-mail is theirs, so the account counts as verified
    sql(
        """
        UPDATE account_table SET password_hash = %s, verified_at = COALESCE(verified_at, now())
        WHERE account_id = %s
        """,
        (hash_password(new_password), account_id)
    )
    sql(
        "UPDATE token_table SET used_at = now() WHERE account_id = %s AND purpose = 'reset' AND used_at IS NULL",
        (account_id,)
    )
    rows = sql("SELECT account_email FROM account_table WHERE account_id = %s", (account_id,))
    if rows:
        log_event(rows[0]["account_email"], "password_reset")


# ---------- Delete account ----------

# PDPA: the customer can delete their account at any time (their reports are deleted with it).
# For safety they must type their password again.
def delete_account(account_id: int, password: str) -> None:
    rows = sql("SELECT account_email, password_hash FROM account_table WHERE account_id = %s", (account_id,))
    if not rows or not check_password(password, rows[0]["password_hash"]):
        raise AccountError("The password you entered is incorrect. Your account has not been deleted.")
    sql("DELETE FROM account_table WHERE account_id = %s", (account_id,))
    if rows:
        log_event(rows[0]["account_email"], "account_deleted")


# PDPA s.30 (idea from the Case 1 reference): everything we hold about this customer, for "Download my data"
def export_my_data(account_id: int) -> dict:
    account = sql(
        "SELECT account_name, account_email, created_at, verified_at FROM account_table WHERE account_id = %s",
        (account_id,)
    )[0]
    email_hash = pii_hash(account["account_email"].lower())
    found = {
        "account": account,
        "reports": sql(
            """
            SELECT report_id, message, category, status, final_reply, created_at
            FROM report_table WHERE account_id = %s ORDER BY created_at
            """,
            (account_id,)
        ),
        "consent_records": sql(
            """
            SELECT c.purpose, c.notice_version, c.created_at, n.body AS notice_wording
            FROM consent_table c LEFT JOIN notice_table n ON n.version = c.notice_version
            WHERE c.thread_id = %s ORDER BY c.created_at
            """,
            (f"account-{account_id}",)
        ),
        "security_log": sql(
            "SELECT event, created_at FROM access_log_table WHERE email_hash = %s ORDER BY created_at",
            (email_hash,)
        ),
    }
    log_event(account["account_email"], "data_downloaded")
    return found
