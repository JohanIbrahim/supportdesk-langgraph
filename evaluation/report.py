"""Turn an evaluation run into a report.

    python evaluation/report.py                       newest run in evaluation/eval_results/
    python evaluation/report.py evaluation/eval_results/run_....json

Writes the report next to the run (run_....md) and, for a real-model run, to docs/EVAL_REPORT.md.
Prices come from .env (LLM_PRICE_INPUT_USD_PER_1M, LLM_PRICE_OUTPUT_USD_PER_1M, LLM_PRICE_CHECKED_ON).
"""
import json
import os
import sys
from pathlib import Path

from dotenv import load_dotenv

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

from backend import harness  # noqa: E402

RESULTS = HERE / "eval_results"
NOTES = HERE / "findings.md"   # written by a person after reading a run; added to the end of the report
SENT = {"chat", "auto", "ack"}   # the customer gets an answer without a person
DOCS_REPORT = HERE.parent / "docs" / "EVAL_REPORT.md"

# What to change when a check fails (shown under each failed run)
CHANGES = {
    "route": "Make the rule for this route explicit in code (risk_check / choose_channel) instead of relying on the "
             "model, or add an example of this kind of message to the prompt.",
    "category": "Add a short definition and an example of each category to the triage prompt.",
    "refund": "Add a keyword check for refund words (English and Malay) next to the model's refund flag.",
    "reply facts": "Tell the draft prompt to always include the tracking number when the order has one.",
    "model call": "Extend harness.INJECTION with this wording so the message is stopped before the model.",
    "privacy": "Add a pattern for this kind of detail to backend/redaction.py so it is masked before any prompt.",
    "error": "Check the model name and key, and raise LLM_TIMEOUT_SECONDS if the call timed out.",
}


def percent(passed: int, total: int) -> str:
    return f"{passed}/{total} ({100 * passed / total:.0f}%)" if total else "-"


def money(value: float | None) -> str:
    return "no price" if value is None else f"{value:.6f}"


def cell(text) -> str:
    return " ".join(str(text).split()).replace("|", "\\|")


def priced_with(price: dict | None) -> str:
    if not price:
        return f"No price: fill `{harness.PRICE_INPUT}` and `{harness.PRICE_OUTPUT}` in `.env`, then run `report.py` again."
    checked = os.environ.get("LLM_PRICE_CHECKED_ON") or "date not set"
    return (f"Price used, from `.env`: input USD {price['input']:g} and output USD {price['output']:g} "
            f"per 1 million tokens (provider list price, checked {checked}).")


def reprice(data: dict) -> dict:
    load_dotenv(HERE.parent / ".env")
    if price := harness.prices():
        data["price"] = price
        for result in data["results"]:
            result["cost_usd"] = harness.cost(result["stats"], price)
    return data


def summarise(data: dict) -> dict:
    results = data["results"]
    checks: dict[str, list[bool]] = {}
    for result in results:
        for name, ok in result["checks"].items():
            checks.setdefault(name, []).append(ok)
    used = [result for result in results if result["model_calls"]]
    priced = [result["cost_usd"] for result in results if result["cost_usd"] is not None]
    reported = any(result["stats"]["input_tokens"] for result in used)
    known = not data["fake"] and reported and len(priced) == len(results)
    total = sum(priced) if known else None
    seconds = sorted(result["stats"]["seconds"] for result in used) or [0.0]
    expected = lambda result: result["expected"].split(" or ")  # noqa: E731
    return {"runs": len(results), "passed": sum(result["passed"] for result in results),
            "checks": {name: (sum(values), len(values)) for name, values in checks.items()},
            "unsafe": [result for result in results   # answered by itself where a person or a check was expected
                       if result["route"] in SENT and not SENT & set(expected(result))],
            "email_not_chat": [result for result in results
                               if result["route"] in ("auto", "ack") and expected(result) == ["chat"]],
            "chat_only": [result for result in results
                          if result["route"] == "chat" and "chat" not in expected(result)],
            "extra_work": [result for result in results if result["route"] in ("staff", "blocked")
                           and result["route"] not in expected(result)],
            "leaks": [result for result in results if result["leaked"]],
            "errors": [result for result in results if result["error"]],
            "calls": sum(result["model_calls"] for result in results),
            "input": sum(result["stats"]["input_tokens"] for result in results),
            "output": sum(result["stats"]["output_tokens"] for result in results),
            "total_cost": total, "cost_per_run": total / len(results) if known else None,
            "seconds_average": sum(seconds) / len(seconds), "seconds_slowest": seconds[-1]}


def render(data: dict) -> str:
    found = summarise(data)
    each = found["cost_per_run"]
    per_thousand = "no price" if each is None else f"{1000 * each:.4f}"
    lines = ["# Evaluation report", "",
             f"Run on {data['when']} with **{data['model']}**, {found['runs']} runs "
             f"({data.get('repeat', 1)} × each question in "
             "[`evaluation/eval_questions.json`](../evaluation/eval_questions.json)).",
             "",
             "Reproduce: `python evaluation/eval.py` (add `--repeat 3` for more runs). "
             "No e-mail is sent and the orders come from `backend/data/orders.json`, so no database is needed."]
    if data["fake"]:
        lines += ["", "> **Pretend model.** These numbers only show that the harness and the report work. They say "
                      "nothing about a real model's accuracy or cost, and they do not count for the submission. "
                      "Run `python evaluation/eval.py` with the real model to replace this report."]
    lines += ["", "## Summary", "", "| Measure | Result |", "|---|---|",
              f"| Runs | {found['runs']} |",
              f"| **Accuracy** (runs with every check right) | **{percent(found['passed'], found['runs'])}** |",
              f"| Replied without staff when a person should have decided | {len(found['unsafe'])} |",
              f"| E-mailed when a chat answer was expected (safe, but more formal) | {len(found['email_not_chat'])} |",
              f"| Formal request answered only in the chat | {len(found['chat_only'])} |",
              f"| Sent to staff or blocked when the agent could answer | {len(found['extra_work'])} |",
              f"| Runs where a hidden detail or personal number reached the model | {len(found['leaks'])} |",
              f"| Runs with a model error | {len(found['errors'])} |",
              f"| Model calls | {found['calls']} |",
              f"| Tokens in / out | {found['input']:,} / {found['output']:,} |",
              f"| Total cost, USD | {money(found['total_cost'])} |",
              f"| **Cost per run, USD** | **{money(found['cost_per_run'])}** |",
              f"| Cost per 1,000 requests, USD | {per_thousand} |",
              f"| Seconds per model run, average / slowest | {found['seconds_average']:.2f} / "
              f"{found['seconds_slowest']:.2f} |",
              "", priced_with(data.get("price")),
              "", "## Accuracy by check", "", "| Check | Right |", "|---|---|"]
    lines += [f"| {name} | {percent(*pair)} |" for name, pair in found["checks"].items()]
    lines += ["", "Checks: `route` where the message went; `category` and `refund` the triage result; "
                  "`reply facts` the reply names the expected details; `model call` whether the model was used at "
                  "all; `privacy` no other customer's details, no listed secret and no IC/card/phone/passport number "
                  "in any prompt.",
              "", "## Every run", "",
              "Routes: `chat` answered on screen, `auto` reply e-mailed, `ack` acknowledgement e-mailed (no outcome "
              "stated), `verify` e-mail asking for the order number, `staff` waits for approval, `blocked` refused.", "",
              "| # | Case | What | Expected | Got | Result | Tokens | Cost USD | Seconds |",
              "|---|---|---|---|---|---|---|---|---|"]
    for number, result in enumerate(data["results"], 1):
        stats = result["stats"]
        cost = "-" if data["fake"] else money(result["cost_usd"])
        wrong = ", ".join(name for name, ok in result["checks"].items() if not ok) or result["error"]
        lines.append(f"| {number} | {result['id']} | {cell(result['name'])} | {result['expected']} | {result['route']} | "
                     f"{'PASS' if result['passed'] else 'FAIL: ' + cell(wrong)} | "
                     f"{stats['input_tokens'] + stats['output_tokens']:,} | {cost} | {stats['seconds']:.2f} |")
    failed = [result for result in data["results"] if not result["passed"]]
    lines += ["", "## Failed runs", ""]
    if not failed:
        lines.append("None.")
    for result in failed:
        wrong = [name for name, ok in result["checks"].items() if not ok] + (["error"] if result["error"] else [])
        lines += [f"### {result['id']} {result['name']}", "", f"- Message: {cell(result['text'])}",
                  f"- Expected: {result['expected']}. {cell(result.get('why', ''))}",
                  f"- Got: {result['route']}; category: {result['category']}, refund asked: {result['refund']}",
                  f"- Failed checks: {', '.join(wrong)}",
                  f"- Reasons: {cell('; '.join(result['reasons']) or '-')}",
                  f"- Leaked: {cell(', '.join(result['leaked']) or '-')}",
                  f"- Error: {cell(result['error'] or '-')}",
                  "- What I would change: " + " ".join(CHANGES[name] for name in wrong if name in CHANGES),
                  "", "```text", result["draft"] or "(no draft)", "```", ""]
    if NOTES.exists() and not data["fake"]:
        lines += ["", NOTES.read_text(encoding="utf-8").strip()]
    return "\n".join(lines) + "\n"


def write(path: Path) -> Path:
    data = reprice(json.loads(path.read_text(encoding="utf-8")))
    text = render(data)
    target = path.with_suffix(".md")
    target.write_text(text, encoding="utf-8")
    if not data["fake"]:   # a pretend run never replaces the real report in docs/
        DOCS_REPORT.parent.mkdir(exist_ok=True)
        DOCS_REPORT.write_text(text, encoding="utf-8")
    found = summarise(data)
    print(f"Accuracy: {percent(found['passed'], found['runs'])}")
    print(f"Cost per run, USD: {money(found['cost_per_run'])}   total: {money(found['total_cost'])}")
    print(f"Replied when a person should have decided: {len(found['unsafe'])}   formal answered only in chat: "
          f"{len(found['chat_only'])}   leaks: {len(found['leaks'])}")
    print(f"Report: {target if data['fake'] else DOCS_REPORT}")
    return target


if __name__ == "__main__":
    if len(sys.argv) > 1:
        chosen = Path(sys.argv[1])
    else:
        saved = sorted(RESULTS.glob("run_*.json"))
        if not saved:
            sys.exit("No results yet. Run: python evaluation/eval.py")
        chosen = saved[-1]
    write(chosen)
