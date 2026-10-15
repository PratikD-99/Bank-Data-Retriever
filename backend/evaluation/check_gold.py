"""
Run every gold query on the real database and compare with the values already
confirmed by hand (known_rows). Use this BEFORE trusting the evaluation: a wrong
gold query would blame the system for the question writer's mistake.

Run from the backend/ folder:   python -m evaluation.check_gold
"""
from pathlib import Path

import yaml

from app.config import DB_PATH
from app.db.sql_guard import QueryError, run_query
from app.llm.schema_context import TABLES

QUESTIONS = Path(__file__).with_name("questions.yaml")


def load_questions():
    with open(QUESTIONS, encoding="utf-8") as f:
        return yaml.safe_load(f)["questions"]


def close(a, b, tol):
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return abs(a - b) <= tol
    return a == b


def same_rows(actual, expected, tol):
    if len(actual) != len(expected):
        return False
    key = lambda r: [str(v) for v in r]
    for got, want in zip(sorted(actual, key=key), sorted(expected, key=key)):
        if len(got) != len(want) or not all(close(g, w, tol) for g, w in zip(got, want)):
            return False
    return True


def main() -> None:
    if not DB_PATH.exists():
        raise SystemExit(f"{DB_PATH} not found. Run scripts/clean_data.py first.")

    questions = load_questions()
    problems = 0
    for q in questions:
        label = f"{q['id']} [{q['split']}/{q['type']}] {q['question']}"
        if not q.get("gold_sql"):
            print(f"-    {label}  (no gold query; scored by behaviour)")
            continue
        try:
            result = run_query(DB_PATH, q["gold_sql"], TABLES)
        except QueryError as exc:
            problems += 1
            print(f"FAIL {label}\n       gold query error: {exc}")
            continue

        preview = result.rows[:3]
        known = q.get("known_rows")
        if known is None:
            print(f"OK   {label}\n       result: {preview}   <- check this against what you expect")
        elif same_rows(result.rows, known, q.get("known_tolerance", 0.01)):
            print(f"OK   {label}\n       matches the confirmed values")
        else:
            problems += 1
            print(f"FAIL {label}\n       expected {known}\n       got      {result.rows[:6]}")

    print(f"\n{len(questions)} questions, {problems} problem(s).")


if __name__ == "__main__":
    main()
