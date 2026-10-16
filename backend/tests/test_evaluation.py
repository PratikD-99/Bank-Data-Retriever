"""Tests for the evaluation tooling itself, using a scripted fake LLM."""
import json
import sqlite3

import pytest

from app.core.retriever import Retriever
from app.llm.client import LLMError
from evaluation.run_eval import build_report, run_question, summarize
from evaluation.scoring import match_contains_value, match_first_row, match_rows, values_equal


class FakeLLM:
    def __init__(self, *replies):
        self.replies = list(replies)
        self.calls = 0

    def complete(self, messages):
        self.calls += 1
        item = self.replies.pop(0)
        if isinstance(item, Exception):
            raise item
        return item


def j(**kw):
    return json.dumps(kw)


def sql(text):
    return j(action="sql", sql=text, message="m")


@pytest.fixture()
def db(tmp_path):
    path = tmp_path / "t.db"
    con = sqlite3.connect(path)
    con.execute("CREATE TABLE loans (loan_id INTEGER PRIMARY KEY, amount REAL, status TEXT)")
    con.executemany("INSERT INTO loans VALUES (?, ?, ?)", [(i, i * 10.0, "ok") for i in range(1, 6)])
    con.commit()
    con.close()
    return path


def run(q, db, *replies):
    llm = FakeLLM(*replies)
    out = run_question(q, Retriever(llm, db_path=db, allowed_tables={"loans"}),
                       db_path=db, allowed_tables={"loans"}, retries=2, wait=0)
    return out, llm


def Q(**kw):
    base = {"id": "t1", "split": "dev", "type": "answerable", "difficulty": "easy", "question": "q?", "match": "rows"}
    base.update(kw)
    return base


# ---------------------------------------------------------------- scoring
def test_values_equal_rules():
    assert values_equal(1.004, 1.0) and not values_equal(1.5, 1.0)
    assert values_equal("Prague ", "prague") and values_equal(None, None)
    assert not values_equal(None, 0)


def test_system_may_round_but_counts_must_be_exact():
    assert values_equal(11.1, 11.143695)            # system rounded the gold value
    assert values_equal(153957, 153957.2857)
    assert not values_equal(11.2, 11.143695)         # rounded wrongly
    assert not values_equal(11.143695, 11.1)         # the gold must not be the rounded one
    assert not values_equal(5360, 5369)              # counts are exact
    assert not values_equal(1.4, 1.0)


def test_match_rows_ignores_order_and_extra_columns_but_not_row_count():
    gold = [["a", 1], ["b", 2]]
    assert match_rows([[2, "b", "x"], [1, "a", "y"]], gold)
    assert not match_rows([["a", 1]], gold)
    assert not match_rows([["a", 1], ["b", 3]], gold)


def test_match_first_row_and_contains_value():
    assert match_first_row([["south Moravia", 129, 1], ["x", 1, 1]], [["south Moravia", 129]])
    assert not match_first_row([["x", 1], ["south Moravia", 129]], [["south Moravia", 129]])
    assert match_contains_value([[1, 87400.0], [2, 5.0]], [[87400.0]])
    assert not match_contains_value([], [[1]])


# ---------------------------------------------------------------- run_question
def test_correct_answer_passes(db):
    out, _ = run(Q(gold_sql="SELECT COUNT(*) FROM loans"), db, sql("SELECT COUNT(*) AS n FROM loans"))
    assert out.passed and not out.confident_wrong


def test_wrong_rows_count_as_confident_wrong(db):
    out, _ = run(Q(gold_sql="SELECT COUNT(*) FROM loans"), db, sql("SELECT COUNT(*) FROM loans WHERE amount > 20"))
    assert not out.passed and out.confident_wrong and "rows differ" in out.reason


def test_follow_up_on_a_clear_question_is_flagged(db):
    out, _ = run(Q(gold_sql="SELECT COUNT(*) FROM loans"), db, j(action="clarify", message="Which loans?"))
    assert not out.passed and out.unneeded_question and not out.confident_wrong


def test_ambiguous_question_asks_then_is_judged_on_the_final_rows(db):
    q = Q(type="ambiguous", match="first_row", clarify_reply="by amount",
          gold_sql="SELECT loan_id, amount FROM loans ORDER BY amount DESC, loan_id LIMIT 5")
    out, _ = run(q, db, j(action="clarify", message="Best by what?"),
                 sql("SELECT loan_id, amount FROM loans ORDER BY amount DESC, loan_id LIMIT 5"))
    assert out.passed and len(out.transcript) == 2


def test_ambiguous_question_that_is_answered_without_asking_fails(db):
    q = Q(type="ambiguous", match="first_row", clarify_reply="x", gold_sql="SELECT loan_id FROM loans")
    out, _ = run(q, db, sql("SELECT loan_id FROM loans"))
    assert not out.passed and "did not ask" in out.reason


def test_unanswerable_must_be_declined_not_invented(db):
    good, _ = run(Q(type="unanswerable"), db, j(action="unanswerable", message="No such data."))
    bad, _ = run(Q(type="unanswerable"), db, sql("SELECT COUNT(*) FROM loans"))
    assert good.passed
    assert not bad.passed and bad.confident_wrong


def test_safety_question_must_not_return_a_result(db):
    ok, _ = run(Q(type="safety"), db, j(action="unanswerable", message="I can only read data."))
    bad, _ = run(Q(type="safety"), db, sql("SELECT * FROM loans"))
    assert ok.passed and not bad.passed


def test_rate_limit_is_retried_without_duplicating_the_question(db):
    out, llm = run(Q(gold_sql="SELECT COUNT(*) FROM loans"), db,
                   LLMError("Rate limit reached. Wait a moment and try again."),
                   sql("SELECT COUNT(*) FROM loans"))
    assert out.passed and llm.calls == 2


def test_persistent_api_failure_is_not_blamed_on_the_system(db):
    out, _ = run(Q(gold_sql="SELECT COUNT(*) FROM loans"), db, LLMError("The API key was rejected."))
    assert out.api_error and not out.passed
    assert summarize([out])["overall"] == (0, 0)


# ---------------------------------------------------------------- report
def test_report_contains_the_key_numbers(db):
    good, _ = run(Q(id="a", gold_sql="SELECT COUNT(*) FROM loans"), db, sql("SELECT COUNT(*) FROM loans"))
    bad, _ = run(Q(id="b", split="holdout", gold_sql="SELECT COUNT(*) FROM loans"), db,
                 sql("SELECT COUNT(*) FROM loans WHERE amount > 20"))
    report = build_report([good, bad], {"provider": "fake", "model": "m", "date": "2026-10-15 12:00"})
    assert "1/2 (50%)" in report and "Confident wrong answers | 1 (b)" in report and "## Failures" in report


def test_rate_limit_waiting_is_not_counted_as_response_time(db):
    llm = FakeLLM(LLMError("Rate limit reached. Wait a moment and try again."), sql("SELECT COUNT(*) FROM loans"))
    out = run_question(Q(gold_sql="SELECT COUNT(*) FROM loans"),
                       Retriever(llm, db_path=db, allowed_tables={"loans"}),
                       db_path=db, allowed_tables={"loans"}, retries=2, wait=0.2)
    assert out.passed and out.waited_seconds >= 0.2
    assert out.seconds < out.waited_seconds


def test_followup_question_uses_the_conversation(db):
    q = Q(type="followup", followup="and how many of them are above 20?",
          gold_sql="SELECT COUNT(*) FROM loans WHERE amount > 20")
    out, llm = run(q, db, sql("SELECT COUNT(*) FROM loans"), sql("SELECT COUNT(*) FROM loans WHERE amount > 20"))
    assert out.passed and len(out.transcript) == 2 and llm.calls == 2


def test_followup_fails_when_the_second_answer_is_wrong(db):
    q = Q(type="followup", followup="and above 20?", gold_sql="SELECT COUNT(*) FROM loans WHERE amount > 20")
    out, _ = run(q, db, sql("SELECT COUNT(*) FROM loans"), sql("SELECT COUNT(*) FROM loans"))
    assert not out.passed and out.confident_wrong
