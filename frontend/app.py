"""Riverside Gadgets support system: one app, one terminal.

    python -m streamlit run frontend/app.py      (run from the project folder)

Everyone starts on the sign-in page. After signing in:
- a customer (account_role 'customer') sees the Customer page
- a staff member (account_role 'emp') sees the Staff page
Signing out clears the session and goes back to the sign-in page.
"""
import sys
from pathlib import Path

import streamlit as st

# Let the pages import the backend package, whichever folder Streamlit is started from
ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend import accounts  # noqa: E402

if "user" not in st.session_state:
    st.session_state.user = None

user = st.session_state.user
is_staff = bool(user) and user.get("account_role") == accounts.STAFF_ROLE

st.set_page_config(
    page_title="Riverside Gadgets Support",
    page_icon=":material/support_agent:",
    layout="wide" if is_staff else "centered",
)

login_page = st.Page("login_page.py", title="Sign in", icon=":material/login:")
customer_page = st.Page("customer_page.py", title="My account", icon=":material/person:")
staff_page = st.Page("staff_page.py", title="Staff desk", icon=":material/support_agent:")

# A password-reset link always opens the sign-in page
if user is None or "reset" in st.query_params:
    page = login_page
elif is_staff:
    page = staff_page
else:
    page = customer_page

st.navigation([page], position="hidden").run()
