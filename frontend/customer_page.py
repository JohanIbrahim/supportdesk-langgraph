"""Customer page (shown by app.py after a customer signs in). Five tabs:
My Orders, Support, Product Enquiries (AI), My Requests, Privacy & Consent.

- Sign out wipes the whole session, so the browser back button cannot return to the chat.
- Deleting the account needs the password typed again.
The chat uses the verified e-mail, and the page never shows order details: answers go to the customer's e-mail.
"""
import json

import streamlit as st

from backend import accounts
from backend import db
from backend import gmail_tool
from backend import graph as support
from backend import harness
from backend import privacy
from backend import products
from backend import reports
from backend import tools
from shared import get_graph

app_graph = get_graph()

if "chat" not in st.session_state:
    st.session_state.chat = []


# Rule 8: wipe everything this browser tab knew, so "back" has nothing to go back to
def log_out():
    for key in list(st.session_state.keys()):
        del st.session_state[key]
    st.query_params.clear()


st.title("Riverside Gadgets Customer Support")
st.caption("Track your orders, get help with a purchase and manage your privacy settings in one place.")

user = st.session_state.user
ai_on = privacy.ai_consent(user["account_id"])

top, out = st.columns([4, 1])
top.markdown(f"Welcome back, **{user['account_name']}**  \n{user['account_email']} · AI assistance: **{'On' if ai_on else 'Off'}**")
out.button("Sign out", on_click=log_out, width="stretch")


# Send one support request: through the AI agent if the customer agreed, otherwise straight to staff
def send_request(text: str) -> str:
    check = harness.check_input(text)   # input check: length, clean-up, prompt injection
    if check["blocked"]:
        return f"Sorry, we could not send that message. {check['blocked']}"
    text = check["text"]
    thread_id = support.new_thread_id()
    message = privacy.mask_pii(text)   # IC / card / phone numbers never reach the agent or the database
    reference = thread_id[:8].upper()

    if not ai_on:
        reports.save_report(thread_id, user, message, {}, None, ai_used=False)
        return (f"Thank you. Your request has been received (reference **{reference}**). As AI assistance is "
                "turned off, a member of our support team will review it and reply to you by email.")

    try:
        with st.spinner("Processing your request..."):
            support.run_case(app_graph, thread_id, message, user["account_email"], user["account_name"])
    except gmail_tool.MailError:
        pass  # the case is saved; staff will see that no e-mail went out

    values = support.case_state(app_graph, thread_id)
    review = support.pending_review(app_graph, thread_id)
    reports.save_report(thread_id, user, message, values, review)

    # Small talk / general question: the agent answered right here in the chat
    if values.get("decision") == "chat":
        return values["final_reply"]

    # Tell the customer what happens next; the reply itself goes to their e-mail
    if values.get("acknowledgement") and values.get("delivery"):
        return (f"Thank you. We have received your request (reference **{reference}**) and our team is looking "
                "into it. We have sent a confirmation to your email and will update you there.")
    if review:
        return (f"Thank you. Your request (reference **{reference}**) has been passed to our support team for review. "
                "We will reply to you by email.")
    if values.get("delivery"):
        return f"Thank you. We have replied to your request (reference **{reference}**). Please check your email inbox."
    return f"Thank you. Your request (reference **{reference}**) has been received. We will reply to you by email."


orders_tab, support_tab, product_tab, requests_tab, privacy_tab = st.tabs(
    ["My Orders", "Support", "Product Enquiries", "My Requests", "Privacy & Consent"]
)

# ---------- My orders: only orders of the verified e-mail ----------
with orders_tab:
    orders = db.orders_for_email(user["account_email"])
    if not orders:
        st.info("No orders were found for this email address. If you placed orders with a different email address, "
                "please contact our support team.")
    for order in orders:
        with st.container(border=True):
            st.markdown(f"**{order['order_id']}** · {order['item']}")
            c1, c2, c3 = st.columns(3)
            c1.metric("Amount", f"RM {order['amount_rm']:.2f}")
            c2.metric("Status", order["status"].capitalize())
            c3.metric("Ordered", f"{order['ordered_days_ago']} days ago")
            st.caption(tools.describe_order(order))
            with st.form(f"ask_{order['order_id']}", clear_on_submit=True):
                question = st.text_input("Have a question about this order?", placeholder="For example: When will my parcel arrive?")
                if st.form_submit_button("Contact support") and question.strip():
                    st.success(send_request(f"About order {order['order_id']}: {question}"))

# ---------- Support chat: requests about orders, refunds, problems ----------
with support_tab:
    st.caption("Please include your order number (for example, RG-1003) so we can assist you quickly. "
               "For your security, never share your IC number, card details or password.")
    if not ai_on:
        st.info("AI assistance is turned off. A member of our support team will review your message and reply by email.")

    for message in st.session_state.chat:
        with st.chat_message(message["role"]):
            st.markdown(message["text"])

    prompt = st.chat_input("How can we help you today?", key="support_input")
    if prompt:
        st.session_state.chat.append({"role": "user", "text": prompt})
        st.session_state.chat.append({"role": "assistant", "text": send_request(prompt)})
        st.rerun()

# ---------- Product chat: questions about products and shop policy ----------
with product_tab:
    if "product_chat" not in st.session_state:
        st.session_state.product_chat = []

    with st.expander("Our product range", expanded=not ai_on):
        st.dataframe(products.product_table(), hide_index=True, width="stretch")

    if not ai_on:
        st.info("Product enquiries are answered by our AI assistant. To use this service, please turn on AI "
                "assistance under **Privacy & Consent**. Alternatively, you may send your question to our "
                "support team using the **Support** tab.")
    else:
        st.caption("Ask us about our products, pricing, availability, warranty, delivery or returns. "
                   "For questions about a specific order, please use the Support tab.")
        for message in st.session_state.product_chat:
            with st.chat_message(message["role"]):
                st.markdown(message["text"])

        question = st.chat_input("Ask about a product", key="product_input")
        if question:
            with st.spinner("Preparing a response..."):
                try:
                    reply = products.answer(question, st.session_state.product_chat)
                except Exception:
                    reply = ("We apologise, our product assistant is temporarily unavailable. Please try again shortly "
                             "or contact our support team.")
            st.session_state.product_chat += [{"role": "user", "text": question},
                                              {"role": "assistant", "text": reply}]
            st.rerun()

# ---------- My requests: every request this customer sent, with its status and reply ----------
with requests_tab:
    mine = reports.for_account(user["account_id"])
    if not mine:
        st.info("You have no support requests at the moment.")
    for report in mine:
        label = reports.STATUS_LABELS[report["status"]]
        when = report["created_at"].astimezone().strftime("%d %b %Y %H:%M")
        with st.expander(f"{report['report_id'][:8].upper()} · {when} · {label}"):
            st.markdown(f"**Your message:** {report['message']}")
            if report["status"] == "answered" and report["final_reply"]:
                st.markdown("**Our response** (a copy was also sent to your email):")
                st.text(report["final_reply"])
            elif report["status"] == "escalated":
                st.write("Your request has been referred to a senior member of our team, who will contact you by email.")
            else:
                st.write("Your request is being reviewed. We will update you by email.")

# ---------- Privacy & consent ----------
with privacy_tab:
    st.subheader("AI assistance")
    if ai_on:
        st.success("AI assistance is **on**. Your messages (with personal identifiers removed) and order details "
                   "may be shared with "
                   f"{privacy.settings()['ai_recipient']} to help us respond to you more quickly.")
        if st.button("Withdraw consent for AI assistance / Tarik balik persetujuan bantuan AI"):
            privacy.set_ai_consent(user["account_id"], user["account_email"], False)
            st.rerun()
    else:
        st.info("AI assistance is **off**. Our support team will respond to your requests by email. "
                "Product Enquiries are unavailable while AI assistance is off.")
        with st.form("ai_on_form"):
            agree_ai = st.checkbox(privacy.ai_consent_wording())
            if st.form_submit_button("Turn on AI assistance / Hidupkan bantuan AI") and agree_ai:
                privacy.set_ai_consent(user["account_id"], user["account_email"], True)
                st.rerun()

    st.subheader("Consent history")
    names = {"account": "Accepted the privacy notice", "ai_chat": "Consented to AI assistance",
             "ai_chat_withdrawn": "Withdrew consent for AI assistance"}
    st.dataframe(
        [{"What": names[row["purpose"]], "When": row["created_at"].astimezone().strftime("%d %b %Y %H:%M"),
          "Notice version": row["notice_version"]} for row in privacy.consent_history(user["account_id"])],
        hide_index=True, width="stretch",
    )
    with st.expander("View the privacy notice / Lihat notis privasi"):
        st.markdown(privacy.notice("en"))
        st.divider()
        st.markdown(privacy.notice("ms"))

    # PDPA s.30: a copy of everything we hold about the customer
    st.subheader("Access your data")
    st.write("Download a copy of the personal data we hold about you, including your account details, "
             "support requests, consent records and account activity.")
    if st.button("Prepare my data"):
        st.session_state.my_data = json.dumps(accounts.export_my_data(user["account_id"]), indent=2, default=str)
    if st.session_state.get("my_data"):
        st.download_button("Download my data (JSON)", st.session_state.my_data, file_name="my_data.json",
                           mime="application/json")

    # PDPA: delete the account, with the password typed again
    st.subheader("Delete account")
    st.write("Deleting your account permanently removes your name, email address, password and support requests "
             "from our system. This action cannot be undone, and you will be signed out.")
    with st.form("delete_form", clear_on_submit=True):
        confirm_password = st.text_input("Enter your password to confirm", type="password")
        delete = st.form_submit_button("Permanently delete my account", type="primary")
    if delete:
        try:
            accounts.delete_account(user["account_id"], confirm_password)
            log_out()
            st.rerun()
        except accounts.AccountError as error:
            st.error(str(error))
