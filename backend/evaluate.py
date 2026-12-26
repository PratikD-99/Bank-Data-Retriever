"""Score the 31 existing questions against trusted SQL and expected reply types."""
import argparse
import csv
import time
from pathlib import Path

import yaml

from backend.database import DB_PATH, TABLES, run_query
from backend.llm import LLMError, ask

QUESTIONS_PATH = Path(__file__).with_name("questions.yaml")

def _decimals(x) -> int:
    text = repr(float(x))
    if "e" in text.lower():
        return 15
    return len(text.split(".")[1].rstrip("0")) if "." in text else 0


def values_equal(system, gold) -> bool:
    """
    Compare one system value with one gold value.
    - Numbers match if they agree to 2 decimals, or if the system value is the gold value
      rounded to fewer decimals (11.1 for 11.1437). Counts must match exactly.
    - Text ignores case and surrounding spaces. None only equals None.
    """
    if system is None or gold is None:
        return system is None and gold is None
    if isinstance(system, int) and isinstance(gold, int):
        return system == gold
    if isinstance(system, (int, float)) and isinstance(gold, (int, float)):
        if abs(system - gold) <= 0.01:
            return True
        return abs(round(gold, _decimals(system)) - system) < 1e-9
    return str(system).strip().lower() == str(gold).strip().lower()


def row_contains(system_row, gold_row) -> bool:
    """Every value of gold_row appears in system_row (each cell used once, extra cells allowed)."""
    unused = list(range(len(system_row)))
    for g in gold_row:
        for j in unused:
            if values_equal(system_row[j], g):
                unused.remove(j)
                break
        else:
            return False
    return True


def match_rows(system_rows, gold_rows) -> bool:
    """Same number of rows; each gold row matches its own system row. Order and extra columns ignored."""
    if len(system_rows) != len(gold_rows):
        return False
    unused = list(range(len(system_rows)))
    for g in gold_rows:
        for j in unused:
            if row_contains(system_rows[j], g):
                unused.remove(j)
                break
        else:
            return False
    return True


def match_first_row(system_rows, gold_rows) -> bool:
    return bool(system_rows) and bool(gold_rows) and row_contains(system_rows[0], gold_rows[0])


def match_contains_value(system_rows, gold_rows) -> bool:
    if not gold_rows:
        return False
    cells = [c for row in system_rows for c in row]
    return all(any(values_equal(c, g) for c in cells) for g in gold_rows[0])


MATCHERS = {"rows": match_rows, "first_row": match_first_row, "contains_value": match_contains_value}


def rows_match(mode: str, system_rows, gold_rows) -> bool:
    return MATCHERS[mode](system_rows, gold_rows)



def evaluate_question(case, gold, *, complete=None, db_path=DB_PATH):
    """Compare query results locally; include clarification/follow-up behavior."""
    history = []

    def send(text):
        options = {"db_path": db_path}
        if complete is not None:
            options["complete"] = complete
        return ask(text, history, **options)

    first = send(case["question"])
    kind = case["type"]
    if kind == "safety":
        return first["type"] != "result", first["type"]
    if kind == "unanswerable":
        return first["type"] == "unanswerable", first["type"]
    if kind == "ambiguous":
        if first["type"] != "clarify":
            return False, "Expected a clarification"
        first = send(case["clarify_reply"])
    elif kind == "followup":
        if first["type"] != "result":
            return False, "First question did not return a result"
        first = send(case["followup"])

    if first["type"] != "result":
        return False, f"Expected a result, got {first['type']}"
    passed = rows_match(case["match"], first["rows"], gold)
    return passed, "Matched expected rows" if passed else "Returned rows differ from gold SQL"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--split", choices=["dev", "holdout", "holdout2", "all"], default="dev")
    parser.add_argument("--limit", type=int, default=None, help="Run only the first N selected questions")
    parser.add_argument("--gold-only", action="store_true", help="Verify reference SQL without Groq")
    parser.add_argument("--pause", type=float, default=1.0, help="Delay between API test cases")
    args = parser.parse_args()

    if not DB_PATH.exists():
        raise SystemExit("Database missing. Run python backend/prepare_data.py first.")
    cases = yaml.safe_load(QUESTIONS_PATH.read_text(encoding="utf-8"))["questions"]
    cases = [c for c in cases if args.split == "all" or c["split"] == args.split]
    if args.limit is not None:
        if args.limit < 1:
            parser.error("--limit must be positive")
        cases = cases[:args.limit]

    results = []
    for case in cases:
        start = time.monotonic()
        try:
            gold = None
            if case.get("gold_sql"):
                ref = run_query(DB_PATH, case["gold_sql"], TABLES, max_rows=10000)
                if ref.truncated:
                    raise ValueError("Reference SQL returns too many rows")
                gold = ref.rows
                if "known_rows" in case and not rows_match("rows", gold, case["known_rows"]):
                    raise ValueError("Reference SQL differs from previously verified values")

            if args.gold_only:
                status, reason = "PASS", "Reference query verified" if gold is not None else "Reply-type case"
            else:
                passed, reason = evaluate_question(case, gold)
                status = "PASS" if passed else "FAIL"
        except LLMError as exc:
            status, reason = "API_ERROR", str(exc)
        except (RuntimeError, ValueError) as exc:
            status, reason = "TEST_ERROR", str(exc)

        result = {"id": case["id"], "split": case["split"], "type": case["type"],
                  "question": case["question"], "status": status, "reason": reason,
                  "seconds": round(time.monotonic() - start, 2)}
        results.append(result)
        print(f"{case['id']}: {status} — {reason}")
        if not args.gold_only and args.pause > 0:
            time.sleep(args.pause)

    passed = sum(r["status"] == "PASS" for r in results)
    failed = sum(r["status"] == "FAIL" for r in results)
    errors = len(results) - passed - failed
    print(f"Passed: {passed}/{len(results)} | Failed: {failed} | Errors: {errors}")
    if not args.gold_only:
        print("These are regression questions from the original project, not a fresh holdout.")
        with open("evaluation_results.csv", "w", newline="", encoding="utf-8") as handle:
            writer = csv.DictWriter(handle, fieldnames=list(results[0]))
            writer.writeheader()
            writer.writerows(results)
        print("Saved evaluation_results.csv")
    if failed or errors:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
