import json
import zlib
from datetime import datetime, timezone

from backend import accounts
import altair as alt
from backend import graph as support
import streamlit as st
from backend import tools
from backend import gmail_tool
from backend import db
from backend import reports
from shared import get_graph

# Only staff ("emp") reach this page; app.py checks the role. Check again, so removing the role works at once.
staff = accounts.staff_account(st.session_state.user["account_id"])
if not staff:
    st.session_state.clear()
    st.rerun()


def sign_out():
    st.session_state.clear()


datas = json.loads((tools.DATA / "sample_tickets.json").read_text(encoding="utf-8"))

app_graph = get_graph()

@st.cache_resource
def purge_logs_once():
    return db.purge_old_logs()

purge_logs_once()

def load_data():
    data = datas[st.session_state.sample_idx]
    st.session_state.ticket_text = data["text"]
    st.session_state.ticket_email = data["email"]


def ask(action: str):
    st.session_state.action = action


if "ticket_text" not in st.session_state:
    st.session_state.sample_idx = 0
    load_data()
    st.session_state.history = []
    st.session_state.thread_id = None

with st.sidebar:
    st.caption(f"Signed in as **{staff['account_name']}**  \n{staff['account_email']}")
    st.button("Sign out", on_click=sign_out, width="stretch")

st.title("Staff desk")
st.caption("Riverside Gadgets · Customer support")

def show_update(node: str, changes: dict, box):
    box.write(f"**{support.NODE_TITLES[node]}**: {' '.join(changes.get('log', []))}")

def stream_into_status(stream, label: str):
    with st.status(label, expanded=True) as status:
        try:
            for update in stream:
                for node, changes in update.items():
                    if node != "__interrupt__":
                        show_update(node, changes, st)
            status.update(label="Agent step finished", state="complete", expanded=False)
        except gmail_tool.MailError as error:
            st.error(f"NOT SENT: {error}")
            status.update(label="Not sent", state="error", expanded=True)

# Show customer text exactly as typed (no markdown tricks), keeping its line breaks
def as_text(text: str) -> str:
    for ch in "\\`*_#$[]<>|~":
        text = text.replace(ch, "\\" + ch)
    return text.replace("\n", "  \n")


# ---------- Report lists ----------
def waiting_for(created) -> str:
    minutes = int((datetime.now(timezone.utc) - created).total_seconds() // 60)
    if minutes < 60:
        return f"{minutes} min"
    if minutes < 24 * 60:
        return f"{minutes // 60} h {minutes % 60} min"
    return f"{minutes // (24 * 60)} d {minutes % (24 * 60) // 60} h"


# Show reports as a table; clicking a row opens that report in the Case panel on the right
def report_list(rows: list[dict], key: str, show_waiting: bool = False):
    table = [
        {
            "Reference": r["report_id"][:8].upper(),
            "Received": r["created_at"].astimezone().strftime("%d %b %H:%M"),
            **({"Waiting": waiting_for(r["created_at"])} if show_waiting else {}),
            "Customer": r["customer_name"],
            "Category": (r["category"] or "-").replace("_", " "),
            "Urgency": r["urgency"] or "-",
            "Status": reports.STATUS_LABELS[r["status"]],
        }
        for r in rows
    ]
    # The key changes when the list changes, so an old row selection never opens the wrong report
    list_id = zlib.crc32("".join(r["report_id"] for r in rows).encode())
    picked = st.dataframe(table, hide_index=True, width="stretch", on_select="rerun",
                          selection_mode="single-row", key=f"{key}_{list_id}")
    st.caption("Click a row to open the case on the right.")

    # Open the report the staff member clicked (only when they click a different row)
    report_id = rows[picked.selection.rows[0]]["report_id"] if picked.selection.rows else None
    if report_id and report_id != st.session_state.get(f"last_{key}"):
        st.session_state.thread_id = report_id
    st.session_state[f"last_{key}"] = report_id


# Lists on the left, the open case on the right
list_col, case_col = st.columns([5, 4], gap="large")

# Case panel first: an approve / reject runs before the lists load, so the numbers are current
with case_col:
    st.subheader("Case details")
    action = st.session_state.pop("action", None)
    if action == "run":
        st.session_state.thread_id = support.new_thread_id()
        stream_into_status(
            support.start_case(
                app_graph,
                st.session_state.thread_id,
                st.session_state.ticket_text,
                st.session_state.ticket_email,
            ),
            "Agent is running...",
        )
    elif action in ("approve", "reject") and st.session_state.thread_id:
        thread = st.session_state.thread_id
        original = (support.pending_review(app_graph, thread) or {}).get("draft", "")
        edited = st.session_state.get(f"edit_{thread}", original)
        answer = {
            "action": (
                "reject"
                if action == "reject"
                else ("edit" if edited.strip() != original.strip() else "approve")
            ),
            "text": edited,
            "note": st.session_state.get(f"note_{thread}", ""),
        }
        stream_into_status(
            support.resume_case(app_graph, thread, answer), "Finishing the case..."
        )
        reports.update_report(thread, support.case_state(app_graph, thread), support.pending_review(app_graph, thread))


with list_col:
    pending = reports.pending_reports()
    work = reports.work_summary()
    pending_tab, dashboard_tab, all_tab, test_tab = st.tabs(
        [f"Pending approval ({len(pending)})", "Dashboard", "All reports", "Test the agent"]
    )

    # ---------- Pending approval: everything staff still have to act on ----------
    with pending_tab:
        top, refresh = st.columns([5, 1])
        top.markdown(f"**{len(pending)}** report(s) waiting for staff, oldest first.")
        refresh.button("Refresh", width="stretch", key="refresh_pending")
        if not pending:
            st.success("Nothing is waiting. All customer reports have been handled.")
        else:
            review_count = sum(r["status"] == "waiting_review" for r in pending)
            st.caption(f"{review_count} AI draft(s) to approve or reject · "
                       f"{len(pending) - review_count} report(s) to answer by hand (AI was off or not finished).")
            report_list(pending, "pending", show_waiting=True)

    # ---------- Dashboard: work done and work waiting ----------
    with dashboard_tab:
        st.markdown("**Jobs completed** (answered, asked the customer to verify, or escalated)")
        c1, c2, c3 = st.columns(3)
        c1.metric("Today", work["done_today"], border=True)
        c2.metric("Yesterday", work["done_yesterday"], border=True)
        c3.metric("Past 7 days", work["done_week"], border=True)

        st.markdown("**Pending today**")
        p1, p2, p3 = st.columns(3)
        p1.metric("Pending now", work["pending_now"], border=True)
        p2.metric("New today", work["pending_new_today"], border=True)
        p3.metric("From earlier days", work["pending_older"], border=True)

        st.markdown("**Completed jobs, last 7 days**")
        days = reports.done_per_day()
        if not any(r[status] for r in days for status in reports.DONE):
            st.info("No completed jobs in the last 7 days.")
        else:
            chart_rows = [
                {"Day": r["day"].strftime("%a %d %b"), "Result": reports.STATUS_LABELS[status][2:],
                 "Jobs": r[status]}
                for r in days for status in reports.DONE
            ]
            chart = alt.Chart(alt.Data(values=chart_rows)).mark_bar().encode(
                x=alt.X("Day:N", sort=None, title=None, axis=alt.Axis(labelAngle=0)),
                y=alt.Y("Jobs:Q", title="Jobs", axis=alt.Axis(tickMinStep=1, format="d")),
                color=alt.Color("Result:N", title=None, legend=alt.Legend(orient="bottom"),
                                scale=alt.Scale(domain=[reports.STATUS_LABELS[x][2:] for x in reports.DONE],
                                                range=["#2e7d32", "#1565c0", "#c62828"])),
                tooltip=["Day:N", "Result:N", "Jobs:Q"],
            ).properties(height=260)
            st.altair_chart(chart, width="stretch")
        st.caption(f"Days follow {reports.TIMEZONE.replace('_', ' ')} time.")

        st.markdown("**All reports by status**")
        counts = reports.count_by_status()
        st.dataframe([{"Status": label, "Reports": counts.get(status, 0)}
                      for status, label in reports.STATUS_LABELS.items()], hide_index=True, width="stretch")

    # ---------- All reports, with a status filter ----------
    with all_tab:
        filter_col, refresh_col = st.columns([5, 1])
        choice = filter_col.radio(
            "Show",
            ["All"] + list(reports.STATUS_LABELS),
            format_func=lambda s: "All" if s == "All" else reports.STATUS_LABELS[s],
            horizontal=True,
            key="report_filter",
        )
        refresh_col.button("Refresh", width="stretch", key="refresh_all")
        rows = reports.list_reports(None if choice == "All" else choice)
        if not rows:
            st.caption("No customer reports here yet.")
        else:
            report_list(rows, f"all_{choice}")

    # ---------- Staff test: run a sample ticket without a customer account ----------
    with test_tab:
        st.caption("Try the agent with a sample or your own ticket. Test tickets are not saved as customer reports.")
        st.selectbox(
            "Sample tickets",
            range(len(datas)),
            format_func=lambda i: datas[i]["title"],
            key="sample_idx",
            on_change=load_data,
        )
        st.text_area("Customer ticket", key="ticket_text", height=160)
        st.text_input("Customer email", key="ticket_email")
        st.button("Run the agent", type="primary", on_click=ask, args=("run",), width="stretch")
        with st.expander("How the agent works"):
            st.markdown(
                "1. Triage: the AI reads the ticket\n"
                "2. Choose chat or e-mail: small talk and general questions are answered in the chat\n"
                "3. Look up the order\n"
                "4. Find the relevant policy\n"
                "5. Draft a reply\n"
                "6. Check the risk rules\n"
                "7. Human review, if a risk rule applies\n"
                "8. Send the reply or escalate"
            )
            st.caption(f"Always sent to a person: a refund over RM {support.REFUND_LIMIT_RM}, a refund with no matching "
                       "order, or a legal word. An angry customer, high urgency or no policy text also go to a person, "
                       "unless the e-mail is only an acknowledgement (no outcome stated): then it is sent automatically.")

# Sidebar: quick numbers for today
with st.sidebar:
    st.divider()
    st.markdown("**Today**")
    s1, s2 = st.columns(2)
    s1.metric("Pending", work["pending_now"])
    s2.metric("Completed", work["done_today"])


with case_col:
    thread = st.session_state.thread_id
    if not thread:
        st.info("Select a report from the list to open it here.")
    else:
        values = support.case_state(app_graph, thread)
        review = support.pending_review(app_graph, thread)
        report = reports.get_report(thread)

        # ---------- Who, when, status ----------
        st.markdown(f"#### Report {thread[:8].upper()}")
        if report:
            st.markdown(
                f"{reports.STATUS_LABELS[report['status']]}  \n"
                f"**{report['customer_name']}** · {report['customer_email']}  \n"
                f"Received {report['created_at'].astimezone().strftime('%d %b %Y, %H:%M')}"
                + ("" if report["ai_used"] else " · AI not used (the customer has AI turned off)")
            )
        else:
            st.markdown(f"Staff test ticket · {values.get('customer_email', '')}")

        # ---------- What the customer wrote ----------
        st.markdown("**Customer message**")
        with st.container(border=True):
            st.markdown(as_text(report["message"] if report else values.get("ticket", "")))

        # ---------- What the AI understood ----------
        if values.get("category"):
            st.markdown("**AI triage**")
            with st.container(border=True):
                t1, t2 = st.columns(2)
                t1.markdown(f"Category  \n**{values['category'].replace('_', ' ').capitalize()}**")
                t2.markdown(f"Urgency  \n**{values['urgency'].capitalize()}**")
                t3, t4 = st.columns(2)
                t3.markdown(f"Sentiment  \n**{values['sentiment'].capitalize()}**")
                t4.markdown(f"Refund requested  \n**{'Yes' if values.get('refund_requested') else 'No'}**")
                st.caption(f"Summary: {values['summary']}")

        # ---------- Order check ----------
        if "order" in values:
            st.markdown("**Order check**")
            if values.get("verified"):
                st.success(tools.describe_order(values["order"]))
            else:
                st.warning("No order could be matched to this customer's email, so no order details were used.")
        if values.get("policy"):
            with st.expander("Policy text the agent was allowed to use"):
                st.markdown(as_text(values["policy"]))

        # ---------- Staff must decide ----------
        if review:
            st.markdown("**Your decision**")
            st.warning("A person must review this case because:\n" + "\n".join(f"- {r}" for r in review["reasons"]))
            st.text_area("Draft reply (you can edit it before sending)", value=review["draft"],
                         key=f"edit_{thread}", height=340)
            st.text_input("Note for the team lead (used when rejecting)", key=f"note_{thread}")
            b1, b2 = st.columns(2)
            b1.button("Approve & send", type="primary", width="stretch", on_click=ask, args=("approve",))
            b2.button("Reject & escalate", width="stretch", on_click=ask, args=("reject",))

        # ---------- Finished case ----------
        elif values.get("decision") == "rejected" or values.get("delivery"):
            decision = values["decision"]
            st.markdown("**Outcome**")
            if decision == "rejected":
                st.error("Escalated to a team lead. No reply was sent.")
            else:
                label = {"auto": "Sent automatically: no risk found.",
                         "approved": "Sent after a person approved it.",
                         "edited": "Sent after a person edited it.",
                         "need_info": "Asked the customer to confirm the order is theirs.",
                         "acknowledged": "Sent automatically: acknowledgement only, no outcome stated.",
                         "chat": "Answered by the agent in the customer's chat."}.get(decision, "Reply sent.")
                st.success(label)
                st.caption(values["delivery"])
                st.markdown("**Chat answer**" if decision == "chat" else "**Reply that was sent**")
                with st.container(border=True):
                    st.markdown(as_text(values["final_reply"]))
            record = {"ticket": values["ticket"][:60] + ("..." if len(values["ticket"]) > 60 else ""), "category": values["category"], "decision": decision}
            if record not in st.session_state.history:
                st.session_state.history.append(record)

        # ---------- No AI case: staff reply by hand ----------
        elif report and not values:
            if report["status"] == "answered" and report["final_reply"]:
                st.markdown("**Outcome**")
                st.success("Answered by staff.")
                st.markdown("**Reply that was sent**")
                with st.container(border=True):
                    st.markdown(as_text(report["final_reply"]))
            else:
                st.markdown("**Your reply**")
                with st.form(f"staff_reply_{thread}"):
                    reply = st.text_area("Reply to the customer", height=300,
                                         value=f"Dear {report['customer_name'].split()[0]},\n\n"
                                               "Thank you for contacting Riverside Gadgets.\n\n\n\n"
                                               "Kind regards,\nRiverside Gadgets Customer Support")
                    send = st.form_submit_button("Send reply by e-mail", type="primary", width="stretch")
                if send:
                    try:
                        gmail_tool.send_email(report["customer_email"], f"Re: Your support request (Ref {thread[:8].upper()})", reply)
                        reports.save_staff_reply(thread, reply)
                        st.rerun()
                    except gmail_tool.MailError as error:
                        st.error(f"NOT SENT: {error}")

        if values.get("log"):
            with st.expander("Agent log"):
                for line in values["log"]:
                    st.write("- " + line)

st.divider()
if st.session_state.history:
    st.subheader("Cases handled in this session")
    st.dataframe(st.session_state.history, width="stretch", hide_index=True)