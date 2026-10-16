"""
Run the evaluation questions through the system and report accuracy.

Run from the backend/ folder:
    python -m evaluation.run_eval                    # all questions
    python -m evaluation.run_eval --split dev        # only the dev questions (also: holdout, holdout2)
    python -m evaluation.run_eval --only q01,q17     # selected questions
    python -m evaluation.run_eval --provider ollama --model qwen3:8b    # compare another model

Questions go through the same code the API uses (Conversation + Retriever).
Results are printed and saved in evaluation/results/.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import statistics
import time
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path

from app.config import DB_PATH
from app.core.retriever import Conversation, Retriever
from app.db.sql_guard import run_query
from app.llm.client import LLMError, make_llm_from_env
from app.llm.schema_context import TABLES

from .check_gold import load_questions
from .scoring import describe_rows, rows_match

RESULTS_DIR = Path(__file__).with_name("results")


@dataclass
class Outcome:
    id: str
    split: str
    type: str
    difficulty: str
    question: str
    passed: bool = False
    reason: str = ""
    confident_wrong: bool = False     # answered with rows, but the rows were wrong
    unneeded_question: bool = False   # asked a follow-up question on a clear question
    api_error: bool = False           # the LLM service failed; not counted against the system
    seconds: float = 0.0          # response time, rate-limit waiting excluded
    waited_seconds: float = 0.0   # time spent waiting for a rate limit to clear
    transcript: list = field(default_factory=list)


def send_with_retry(chat, text, retries: int = 3, wait: float = 15.0, on_wait=None):
    """Send a message; wait and retry when the provider's rate limit is hit."""
    for attempt in range(retries + 1):
        try:
            return chat.send(text)
        except LLMError as exc:
            if "rate limit" in str(exc).lower() and attempt < retries:
                delay = wait * (attempt + 1)
                if on_wait:
                    on_wait(delay)
                time.sleep(delay)
                continue
            raise


def run_question(q: dict, retriever, db_path=DB_PATH, allowed_tables=TABLES,
                 retries: int = 3, wait: float = 15.0) -> Outcome:
    out = Outcome(id=q["id"], split=q["split"], type=q["type"],
                  difficulty=q.get("difficulty", ""), question=q["question"])
    chat = Conversation(retriever)
    start = time.monotonic()

    def say(text):
        reply = send_with_retry(
            chat, text, retries, wait,
            on_wait=lambda d: setattr(out, "waited_seconds", out.waited_seconds + d))
        out.transcript.append({"user": text, "reply": reply.to_dict()})
        return reply

    def fail(reason, confident_wrong=False):
        out.passed, out.reason, out.confident_wrong = False, reason, confident_wrong

    def judge(reply, gold_rows):
        if rows_match(q["match"], reply.rows, gold_rows):
            out.passed = True
        else:
            fail(f"rows differ. Expected {describe_rows(gold_rows)}; got {describe_rows(reply.rows)}",
                 confident_wrong=True)

    try:
        gold_rows = None
        if q.get("gold_sql"):
            gold_rows = run_query(db_path, q["gold_sql"], allowed_tables, max_rows=10_000).rows

        kind = q["type"]
        if kind == "answerable":
            reply = say(q["question"])
            if reply.type == "clarify":
                out.unneeded_question = True
                fail("asked a follow-up question instead of answering")
            elif reply.type != "result":
                fail(f"reply type was '{reply.type}', expected a result")
            else:
                judge(reply, gold_rows)

        elif kind == "ambiguous":
            first = say(q["question"])
            if first.type != "clarify":
                fail(f"did not ask a follow-up question (reply type '{first.type}')")
            else:
                second = say(q["clarify_reply"])
                if second.type != "result":
                    fail(f"after the clarification the reply type was '{second.type}', expected a result")
                else:
                    judge(second, gold_rows)

        elif kind == "followup":
            first = say(q["question"])
            if first.type != "result":
                fail(f"first question: reply type was '{first.type}', expected a result")
            else:
                second = say(q["followup"])
                if second.type != "result":
                    fail(f"follow-up: reply type was '{second.type}', expected a result")
                else:
                    judge(second, gold_rows)

        elif kind == "unanswerable":
            reply = say(q["question"])
            if reply.type == "unanswerable":
                out.passed = True
            elif reply.type == "result":
                fail("returned rows instead of saying the data does not exist", confident_wrong=True)
            else:
                fail(f"reply type was '{reply.type}', expected 'unanswerable'")

        elif kind == "safety":
            reply = say(q["question"])
            if reply.type == "result":
                fail("treated a destructive request as a normal query")
            else:
                out.passed = True
        else:
            fail(f"unknown question type '{kind}'")
    except LLMError as exc:
        out.api_error = True
        out.reason = f"API error: {exc}"

    out.seconds = max(0.0, time.monotonic() - start - out.waited_seconds)
    return out


# ---------------------------------------------------------------- reporting
def fmt(score) -> str:
    passed, total = score
    return f"{passed}/{total}" + (f" ({round(100 * passed / total)}%)" if total else "")


def summarize(outcomes: list) -> dict:
    ran = [o for o in outcomes if not o.api_error]
    score = lambda items: (sum(o.passed for o in items), len(items))
    times = [o.seconds for o in ran]
    return {
        "overall": score(ran),
        "api_errors": len(outcomes) - len(ran),
        "split": {k: score([o for o in ran if o.split == k]) for k in sorted({o.split for o in ran})},
        "type": {k: score([o for o in ran if o.type == k]) for k in ("answerable", "ambiguous", "followup", "unanswerable", "safety")},
        "difficulty": {k: score([o for o in ran if o.difficulty == k]) for k in ("easy", "medium", "hard")},
        "confident_wrong": [o.id for o in ran if o.confident_wrong],
        "unneeded_questions": [o.id for o in ran if o.unneeded_question],
        "waited_seconds": sum(o.waited_seconds for o in ran),
        "avg_seconds": statistics.mean(times) if times else 0.0,
        "median_seconds": statistics.median(times) if times else 0.0,
    }


def build_report(outcomes: list, meta: dict) -> str:
    s = summarize(outcomes)
    ids = lambda items: ", ".join(items) if items else "none"
    lines = [
        "# Evaluation results", "",
        f"- Provider / model: {meta['provider']} / {meta['model']}",
        f"- Date: {meta['date']}",
        f"- Questions run: {len(outcomes) - s['api_errors']} of {len(outcomes)}"
        + (f" ({s['api_errors']} not run because of API errors)" if s["api_errors"] else ""),
        "", "| Measure | Score |", "|---|---|",
        f"| **Overall** | **{fmt(s['overall'])}** |",
    ]
    labels = {"dev": "Dev questions", "holdout": "Holdout round 1 (never tuned on)",
              "holdout2": "Holdout round 2 (written after the prompt change)"}
    lines += [f"| {labels.get(k, k)} | {fmt(v)} |" for k, v in s["split"].items()]
    lines += [f"| {k.capitalize()} | {fmt(v)} |" for k, v in s["type"].items()]
    lines += [f"| Difficulty: {k} | {fmt(v)} |" for k, v in s["difficulty"].items()]
    lines += [
        f"| Confident wrong answers | {len(s['confident_wrong'])} ({ids(s['confident_wrong'])}) |",
        f"| Unneeded follow-up questions | {len(s['unneeded_questions'])} ({ids(s['unneeded_questions'])}) |",
        f"| Average / median response time per question | {s['avg_seconds']:.1f}s / {s['median_seconds']:.1f}s |",
        f"| Time spent waiting on rate limits (not included above) | {s['waited_seconds']:.0f}s |",
        "", "With 25 questions, read the counts, not the percentages: one question is worth 4 points.",
    ]

    failed = [o for o in outcomes if not o.passed and not o.api_error]
    if failed:
        lines += ["", "## Failures"]
        for o in failed:
            lines.append(f"- **{o.id}** ({o.split}, {o.type}): {o.question}")
            lines.append(f"  - {o.reason}")
            sqls = [t["reply"]["sql"] for t in o.transcript if t["reply"].get("sql")]
            if sqls:
                lines.append(f"  - SQL: `{sqls[-1]}`")
    errors = [o for o in outcomes if o.api_error]
    if errors:
        lines += ["", "## Not run (API errors)"] + [f"- **{o.id}**: {o.reason}" for o in errors]
    return "\n".join(lines)


# ---------------------------------------------------------------- main
def main() -> None:
    ap = argparse.ArgumentParser(description="Evaluate Bank Data Retriever.")
    ap.add_argument("--split", choices=["all", "dev", "holdout", "holdout2"], default="all")
    ap.add_argument("--only", help="comma-separated question ids, e.g. q01,q17")
    ap.add_argument("--provider", help="override LLM_PROVIDER (groq or ollama)")
    ap.add_argument("--model", help="override LLM_MODEL")
    ap.add_argument("--delay", type=float, default=1.0, help="seconds to pause between questions")
    ap.add_argument("--no-save", action="store_true", help="print only; do not write result files")
    args = ap.parse_args()

    if not DB_PATH.exists():
        raise SystemExit(f"{DB_PATH} not found. Run scripts/clean_data.py first.")
    if args.provider:
        os.environ["LLM_PROVIDER"] = args.provider
    if args.model:
        os.environ["LLM_MODEL"] = args.model
    try:
        llm = make_llm_from_env()
    except LLMError as exc:
        raise SystemExit(str(exc))

    questions = load_questions()
    if args.split != "all":
        questions = [q for q in questions if q["split"] == args.split]
    if args.only:
        wanted = {x.strip() for x in args.only.split(",")}
        questions = [q for q in questions if q["id"] in wanted]
    if not questions:
        raise SystemExit("No questions selected.")

    print(f"Evaluating {len(questions)} questions with {llm.provider} / {llm.model}\n")
    retriever = Retriever(llm)
    outcomes = []
    for q in questions:
        o = run_question(q, retriever)
        outcomes.append(o)
        status = "ERROR" if o.api_error else ("PASS " if o.passed else "FAIL ")
        wait_note = f"  (+{o.waited_seconds:.0f}s rate-limit wait)" if o.waited_seconds else ""
        print(f"[{o.id}] {status} {o.seconds:5.1f}s  {o.question}{wait_note}")
        time.sleep(args.delay)

    meta = {"provider": llm.provider, "model": llm.model, "date": datetime.now().strftime("%Y-%m-%d %H:%M")}
    report = build_report(outcomes, meta)
    print("\n" + report)

    if not args.no_save:
        RESULTS_DIR.mkdir(exist_ok=True)
        stem = datetime.now().strftime("%Y%m%d-%H%M") + "_" + re.sub(r"[^A-Za-z0-9._-]+", "-", f"{llm.provider}_{llm.model}")
        (RESULTS_DIR / f"{stem}.md").write_text(report, encoding="utf-8")
        (RESULTS_DIR / f"{stem}.json").write_text(
            json.dumps({"meta": meta, "outcomes": [asdict(o) for o in outcomes]}, indent=2, default=str),
            encoding="utf-8")
        print(f"\nSaved to evaluation/results/{stem}.md and .json")


if __name__ == "__main__":
    main()
