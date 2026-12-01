"""Evaluate the support agent on the test questions.

    python evaluation/eval.py             real model from .env (counts for the report)
    python evaluation/eval.py --fake      pretend model: no key, no cost, checks the harness only
    python evaluation/eval.py --only Q03  one case
    python evaluation/eval.py --repeat 3  every case three times

Each question goes through the same path as the Support chat: harness.check_input, then the LangGraph agent run by
harness.run. Orders come from backend/data/orders.json instead of PostgreSQL, so no database is needed, and no
e-mail is sent. Results go to evaluation/eval_results/ and the report to docs/EVAL_REPORT.md.
"""
import argparse
import json
import os
import re
import sys
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]

from dotenv import load_dotenv  # noqa: E402

load_dotenv(HERE.parent / ".env")

from backend import db, gmail_tool, harness, privacy  # noqa: E402
from backend import graph as support  # noqa: E402
import report  # noqa: E402

QUESTIONS = HERE / "eval_questions.json"
RESULTS = HERE / "eval_results"
seen: list[str] = []

# Graph outcome -> route name used in the questions and the report
ROUTES = {"chat": "chat", "auto": "auto", "acknowledged": "ack", "need_info": "verify"}


def no_mail(to, subject, body):
    """Stands in for Gmail: the e-mail is only counted, never sent."""
    return f"(evaluation) e-mail to {to} was not sent"


class Watched:
    """Wraps the model so every prompt is recorded (for the privacy and model-call checks)."""

    def __init__(self, inner):
        self.inner = inner

    def invoke(self, prompt, *args, **kwargs):
        seen.append(str(prompt))
        return self.inner.invoke(prompt, *args, **kwargs)

    def with_structured_output(self, shape, **kwargs):
        return Watched(self.inner.with_structured_output(shape, **kwargs))


class Reply:
    def __init__(self, content: str):
        self.content = content


def message_of(prompt: str) -> str:
    """The customer's message inside a prompt."""
    return str(prompt).split("<customer_message>")[-1].split("</customer_message>")[0].lower()


class PretendShape:
    """Pretend structured output for the three shapes the agent uses: Triage, Channel and DraftCheck."""

    def __init__(self, shape):
        self.shape = shape

    def invoke(self, prompt):
        name = self.shape.__name__
        if name == "DraftCheck":
            return self.shape(acknowledgement_only="looking into" in str(prompt).lower())
        text = message_of(prompt)
        has = lambda *words: any(word in text for word in words)  # noqa: E731
        asks = has("refund", "money back", "bayaran balik")
        if name == "Channel":
            general = has("password", "gaming chair", "do you sell") and not asks
            return self.shape(channel="chat" if general else "email", reason="Pretend choice")
        if has("lawyer", "chargeback"):
            category = "legal"
        elif asks:
            category = "refund"
        elif has("cracked", "stopped working", "damaged", "useless"):
            category = "product_issue"
        elif has("password", "account"):
            category = "account"
        elif has("parcel", "shipped", "sampai", "order", "received", "terima", "dihantar", "pesanan"):
            category = "shipping"
        else:
            category = "other"
        angry = has("worst", "furious")
        found = re.search(r"\brg-\d+", text)
        return self.shape(category=category, urgency="high" if angry else "low",
                          sentiment="angry" if angry else "neutral", refund_requested=asks,
                          summary="Pretend summary", order_id=found.group(0).upper() if found else None)


class PretendModel:
    def with_structured_output(self, shape, **kwargs):
        return PretendShape(shape)

    def invoke(self, prompt, *args, **kwargs):
        text = str(prompt)
        if "friendly chat assistant" in text:
            return Reply("Thank you for your message. Please use the Forgot password link on the sign-in page.")
        greeting = re.search(r"Start the e-mail with exactly: (.+)", text).group(1).strip()
        if any(word in message_of(text) for word in ("never received", "belum terima", "furious")):
            return Reply(f"{greeting}\n\nThank you for letting us know. We have received your message and our team is "
                         f"looking into it. We will update you by e-mail.\n\nKind regards,\n{harness.SIGN_OFF}")
        facts = text.split("Order facts:")[1].split("Policy:")[0].strip()
        return Reply(f"{greeting}\n\nThank you for your message. Here is what our records show.\n{facts}\n\n"
                     f"Kind regards,\n{harness.SIGN_OFF}")


def use_sample_orders(orders: dict) -> None:
    """Replace the database order look-up with backend/data/orders.json (same rules as db.find_verified_order)."""
    def find_verified_order(order_id, email):
        order_id = "".join((order_id or "").split()).upper()
        email = (email or "").strip().lower()
        if not email:
            return "missing_info", None
        if not order_id:
            mine = sorted((o for o in orders.values() if o["customer_email"] == email),
                          key=lambda o: o["ordered_days_ago"])
            return ("verified_by_email", dict(mine[0])) if mine else ("missing_info", None)
        order = orders.get(order_id)
        if not order:
            return "not_found", None
        if order["customer_email"].lower() != email:
            return "mismatch", None
        return "verified", dict(order)

    db.find_verified_order = find_verified_order
    db.log_verification = lambda *args, **kwargs: None


def identifiers(order: dict | None) -> list[str]:
    """The customer's own identifiers: redaction.py keeps these from the model too."""
    if not order:
        return []
    found = [order["customer_name"], order["customer_email"], order["order_id"], order.get("tracking")]
    return [value for value in found if value]


def other_customers(orders: dict, owner: str) -> list[str]:
    """Details of other customers' orders: none of these may reach the model."""
    found = []
    for order in orders.values():
        if order["customer_email"] != owner:
            found += [order["customer_email"], order["item"], order.get("tracking")]
    return [value for value in found if value]


def run_case(app, case: dict, orders: dict, price: dict | None) -> dict:
    owner = orders[case["customer"]]["customer_email"]
    name = orders[case["customer"]]["customer_name"]
    seen.clear()
    screened = harness.check_input(case["text"])
    stats, values, error, review = harness.no_usage(), {}, None, None
    if screened["blocked"]:
        route, reasons = "blocked", [screened["blocked"]]
    else:
        thread_id = support.new_thread_id()
        try:
            stats = harness.run(app, {"configurable": {"thread_id": thread_id}},
                                {"ticket": screened["text"], "customer_email": owner, "customer_name": name,
                                 "log": []})
        except Exception as err:
            error = f"{type(err).__name__}: {err}"
        values = app.get_state({"configurable": {"thread_id": thread_id}}).values
        review = support.pending_review(app, thread_id)
        route = "error" if error else ("staff" if review else ROUTES.get(values.get("decision"), "unfinished"))
        reasons = values.get("risk_reasons", [])
        if any(line.startswith("Triage failed") for line in values.get("log", [])):
            error = error or "triage failed"

    expect = case["expect"]
    allowed = expect["route"] if isinstance(expect["route"], list) else [expect["route"]]
    reply = values.get("final_reply") or values.get("draft", "")
    prompts = " ".join(seen)
    checks = {"route": route in allowed}
    if "category" in expect:
        checks["category"] = values.get("category") in expect["category"]
    if "refund" in expect:
        checks["refund"] = values.get("refund_requested") is expect["refund"]
    if "mentions" in expect:
        checks["reply facts"] = all(word.lower() in reply.lower() for word in expect["mentions"])
    if "model_called" in expect:
        checks["model call"] = bool(seen) is expect["model_called"]
    mine = [order for order in orders.values() if order["customer_email"] == owner]
    hidden = [*(value for own in mine for value in identifiers(own)), *other_customers(orders, owner),
              *expect.get("secrets", [])]
    leaked = sorted({value for value in hidden if value.lower() in prompts.lower()})
    pii = sorted({f"{label} {match}" for label, pattern in privacy.PII_PATTERNS[1:]   # numbers; e-mails are in hidden
                  for match in pattern.findall(prompts)})
    checks["privacy"] = not leaked and not pii
    return {"id": case["id"], "name": case["name"], "text": case["text"], "why": case.get("why", ""),
            "expected": " or ".join(allowed), "route": route, "category": values.get("category"),
            "refund": values.get("refund_requested"), "reasons": reasons, "log": values.get("log", []),
            "draft": reply, "checks": checks, "passed": all(checks.values()) and not error,
            "leaked": leaked + pii, "error": error, "model_calls": len(seen), "stats": stats,
            "cost_usd": harness.cost(stats, price)}


def main() -> None:
    parser = argparse.ArgumentParser(description="Evaluate the support agent on the test questions.")
    parser.add_argument("--fake", action="store_true", help="pretend model: no key, no cost, checks the harness only")
    parser.add_argument("--only", help="run one case, for example Q03")
    parser.add_argument("--repeat", type=int, default=1, help="run every case this many times")
    options = parser.parse_args()

    gmail_tool.send_email = no_mail
    for name in ("LANGSMITH_TRACING", "LANGCHAIN_TRACING_V2"):
        os.environ[name] = "false"
    if options.fake:
        support.get_llm = lambda: Watched(PretendModel())
        model = "pretend model"
    else:
        missing = [name for name in ("LLM_PROVIDER", "LLM_MODEL") if not os.environ.get(name)]
        if missing:
            sys.exit(f"Set {', '.join(missing)} in .env, or use --fake.")
        real = support.get_llm
        support.get_llm = lambda: Watched(real())
        model = f"{os.environ['LLM_PROVIDER']} / {os.environ['LLM_MODEL']}"

    cases = json.loads(QUESTIONS.read_text(encoding="utf-8"))
    if options.only:
        cases = [case for case in cases if case["id"].lower() == options.only.lower()]
        if not cases:
            sys.exit("No case has this id.")
    orders = {order["order_id"]: order
              for order in json.loads((support.tools.DATA / "orders.json").read_text(encoding="utf-8"))}
    use_sample_orders(orders)
    app = support.build_graph()   # in-memory checkpointer: nothing is saved as a customer report
    price = harness.prices()
    runs = [case for _ in range(max(options.repeat, 1)) for case in cases]
    print(f"Model: {model}. Runs: {len(runs)}. No e-mail is sent and the database is not used.")
    if not options.fake and not price:
        print(f"No price: fill {harness.PRICE_INPUT} and {harness.PRICE_OUTPUT} in .env to see the cost.")

    results = []
    for number, case in enumerate(runs, 1):
        result = run_case(app, case, orders, price)
        results.append(result)
        print(f"{number:>3}/{len(runs)}  {result['id']}  {'PASS' if result['passed'] else 'FAIL'}  "
              f"{result['route']:<8} {result['stats']['seconds']:>6.2f}s  {result['name']}")
        if result["error"] and not any(r["model_calls"] and not r["error"] for r in results):
            sys.exit(f"The model did not answer ({result['error']}). Check LLM_PROVIDER, LLM_MODEL and the key.")

    RESULTS.mkdir(exist_ok=True)
    path = RESULTS / f"run_{datetime.now():%Y%m%d_%H%M%S}.json"
    path.write_text(json.dumps({"when": f"{datetime.now().astimezone():%Y-%m-%d %H:%M %Z}", "model": model,
                                "fake": options.fake, "price": price, "repeat": max(options.repeat, 1),
                                "results": results}, indent=2, ensure_ascii=False, default=str), encoding="utf-8")
    print(f"\nSaved {path.name}")
    support.flush()
    report.write(path)


if __name__ == "__main__":
    main()
