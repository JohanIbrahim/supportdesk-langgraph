"""Sign-in page for everyone: sign in, create an account, forgot password.

After signing in, app.py shows customers the Customer page and staff ("emp") the Staff page.
1. Create account: privacy notice first, agree or disagree. Nothing is collected without agreement.
2. We check the e-mail format and whether it already has an account, then e-mail a 6-digit code.
   Entering the code confirms the account and signs the person in.
3. Forgot password: a reset link that expires in 30 minutes, at most 3 a day.
4. Sign in: at most 5 wrong passwords a minute.
"""
import streamlit as st

from backend import accounts
from backend import db
from backend import gmail_tool
from backend import privacy

for key, start in [("privacy_choice", None), ("pending_email", None), ("existing_email", None)]:
    if key not in st.session_state:
        st.session_state[key] = start


def choose(answer: bool | None):
    st.session_state.privacy_choice = answer


st.title("Riverside Gadgets Customer Support")
st.caption("Sign in to track your orders, get help with a purchase and manage your privacy settings.")

# ---------- The customer clicked the reset-password link ----------
if "reset" in st.query_params:
    reset_token = st.query_params["reset"]

    if not accounts.reset_link_ok(reset_token):
        st.query_params.clear()
        st.error("This password reset link has expired or has already been used. Please request a new link.")
    else:
        st.subheader("Set a new password")
        with st.form("reset_form", clear_on_submit=True):
            new_password = st.text_input(f"New password (minimum {accounts.PASSWORD_MIN_LENGTH} characters)", type="password")
            repeat = st.text_input("Confirm new password", type="password")
            save = st.form_submit_button("Update password", type="primary", width="stretch")

        if save:
            if new_password != repeat:
                st.error("The passwords do not match. Please try again.")
            else:
                try:
                    accounts.reset_password(reset_token, new_password)
                    st.query_params.clear()
                    st.success("Your password has been updated. You can now sign in with your new password.")
                except accounts.AccountError as error:
                    st.error(str(error))
        st.stop()

# ---------- A 6-digit code was sent: confirm the account ----------
def cancel_code():
    st.session_state.pending_email = None


if st.session_state.pending_email:
    email = st.session_state.pending_email
    st.subheader("Verify your email address")
    st.info(f"We have sent a 6-digit verification code to **{email}**. The code is valid for "
            f"{accounts.VERIFY_MINUTES} minutes. If you cannot find it, please check your spam or junk folder.")
    with st.form("code_form", clear_on_submit=True):
        code = st.text_input("Verification code", max_chars=6, placeholder="6-digit code")
        confirm = st.form_submit_button("Verify and sign in", type="primary", width="stretch")

    if confirm:
        try:
            st.session_state.user = accounts.verify_code(email, code)
            st.session_state.pending_email = None
            st.rerun()
        except accounts.AccountError as error:
            st.error(str(error))

    resend, other = st.columns(2)
    if resend.button("Resend code", width="stretch"):
        account = accounts.unverified_account(email)
        try:
            if account:
                accounts.send_verification_code(account["account_id"], account["account_email"], account["account_name"])
            st.success("A new verification code has been sent to your email.")
        except accounts.AccountError as error:
            st.error(str(error))
        except gmail_tool.MailError:
            st.error("We were unable to send the email at this time. Please try again shortly.")
    other.button("Use a different email address", width="stretch", on_click=cancel_code)
    st.stop()

# =====================================================================
# Not logged in: log in, create account, forgot password
# =====================================================================
# =====================================================================
# Sign in, create account, forgot password
# =====================================================================
login_tab, signup_tab, forgot_tab = st.tabs(["Sign in", "Create an account", "Forgot password"])

# Rule 2: log in tab
with login_tab:
    with st.form("login_form", clear_on_submit=True):
        email = st.text_input("Email address")
        password = st.text_input("Password", type="password")
        go = st.form_submit_button("Sign in", type="primary", width="stretch")

    if go:
        try:
            st.session_state.user = accounts.log_in(email, password)
            st.rerun()
        except accounts.AccountError as error:
            if "verify" in str(error):
                st.session_state.pending_email = email.strip().lower()   # show the code form
                st.rerun()
            st.error(str(error))

# Rule 1: account creation tab
with signup_tab:
    # Privacy notice first, agree or disagree
    if st.session_state.privacy_choice is None:
        st.caption("Please read the following notice before creating your account. / Sila baca notis berikut sebelum membuat akaun anda.")
        with st.container(border=True):
            st.markdown(privacy.notice("en"))
            st.divider()
            st.markdown(privacy.notice("ms"))
        # Separate, unticked box: 18 or older and agrees (reg 3(3))
        ticked = st.checkbox(privacy.consent_wording(), key="consent_tick")
        agree, disagree = st.columns(2)
        agree.button("I agree / Saya setuju", type="primary", width="stretch", on_click=choose, args=(True,),
                     disabled=not ticked)
        disagree.button("I do not agree / Saya tidak setuju", width="stretch", on_click=choose, args=(False,))

    # Did not agree: collect nothing
    elif st.session_state.privacy_choice is False:
        st.info(
            "As you have not accepted the privacy notice, we have not collected any of your details and are "
            "unable to create an account for you.\n\n"
            "You are welcome to contact us directly at support@riverside.example.\n\n"
            "Oleh kerana anda tidak menerima notis privasi, kami tidak mengumpul sebarang butiran anda dan "
            "tidak dapat membuat akaun untuk anda."
        )
        st.button("Review the notice again / Semak notis semula", on_click=choose, args=(None,))

    # Agreed: the sign-up form
    else:
        with st.form("signup_form"):
            name = st.text_input("Full name")
            email = st.text_input("Email address", placeholder="name@gmail.com",
                                  help="Please use the email address you used when placing your orders.")
            password = st.text_input(f"Password (minimum {accounts.PASSWORD_MIN_LENGTH} characters)",
                                     type="password", help="Select the eye icon to show or hide your password.")
            repeat = st.text_input("Confirm password", type="password")
            ai_on = st.checkbox(privacy.ai_consent_wording(), value=False,
                                help="You may change this at any time under Privacy & Consent.")
            create = st.form_submit_button("Create account", type="primary", width="stretch")
        st.button("Withdraw my acceptance / Tarik balik penerimaan saya", on_click=choose, args=(None,))

        if create:
            st.session_state.existing_email = None
            if password != repeat:
                st.error("The passwords do not match. Please try again.")
            else:
                try:
                    # create_account checks the e-mail format and the database before any code is sent
                    account_id = accounts.create_account(name, email, password)
                    db.log_consent(f"account-{account_id}", email, privacy.save_notice())   # saves the exact wording too
                    if ai_on:   # separate, optional consent for the AI
                        privacy.set_ai_consent(account_id, email, True)
                    st.session_state.pending_email = email.strip().lower()
                    accounts.send_verification_code(account_id, email.strip().lower(), name.strip())
                    st.rerun()
                except accounts.EmailExistsError as error:
                    st.error(str(error))
                    st.session_state.existing_email = email.strip().lower()
                except accounts.AccountError as error:
                    st.error(str(error))
                except gmail_tool.MailError:
                    st.rerun()   # the code form lets them ask for the code again

        # E-mail already has an account: offer a reset link straight away
        if st.session_state.existing_email:
            st.markdown("Forgotten your password?")
            if st.button("Click here to reset your password", type="tertiary"):
                try:
                    accounts.request_password_reset(st.session_state.existing_email)
                    st.success(f"A password reset link has been sent to {st.session_state.existing_email}.")
                except accounts.AccountError as error:
                    st.error(str(error))
                except gmail_tool.MailError:
                    st.error("We were unable to send the email at this time. Please try again shortly.")
                st.session_state.existing_email = None

# Rule 3, 4, 6: forgot password tab
with forgot_tab:
    st.caption(f"Enter the email address linked to your account and we will send you a link to reset your password. "
               f"The link is valid for {accounts.RESET_MINUTES} minutes.")
    with st.form("forgot_form", clear_on_submit=True):
        email = st.text_input("Email address", key="forgot_email")
        ask_reset = st.form_submit_button("Send reset link", type="primary", width="stretch")

    if ask_reset and not accounts.valid_email(email):
        st.error("Please enter a valid email address (for example, name@gmail.com).")
    elif ask_reset:
        try:
            accounts.request_password_reset(email)
            # Same message whether or not the account exists
            st.success("If an account is registered under this email address, you will receive a password reset link shortly.")
        except accounts.AccountError as error:
            st.error(str(error))
        except gmail_tool.MailError:
            st.error("We were unable to send the email at this time. Please try again shortly.")
