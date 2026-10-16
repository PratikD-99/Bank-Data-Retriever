"""Tests for the conversation logic, using a scripted fake LLM (no network, no API key)."""
import json
import sqlite3

import pytest

from app.llm.client import LLMError, make_llm_from_env
from app.core.retriever import Conversation, Retriever, parse_model_json
from app.llm.prompts import build_system_prompt


class FakeLLM:
    """Returns pre-written replies in order and records what it was sent."""

    def __init__(self, *replies):
        self.replies = list(replies)
        self.calls = []

    def complete(self, messages):
        self.calls.append([dict(m) for m in messages])
        return self.replies.pop(0)


def j(**kwargs):
    return json.dumps(kwargs)


@pytest.fixture()
def db(tmp_path):
    path = tmp_path / "test.db"
    con = sqlite3.connect(path)
    con.execute("CREATE TABLE loans (loan_id INTEGER PRIMARY KEY, amount REAL, status TEXT)")
    con.executemany("INSERT INTO loans VALUES (?, ?, ?)", [(i, i * 10.0, "ok") for i in range(1, 6)])
    con.commit()
    con.close()
    return path


def make(db, *replies, **kw):
    llm = FakeLLM(*replies)
    return llm, Conversation(Retriever(llm, db_path=db, allowed_tables={"loans"}, **kw))


# ---------------------------------------------------------------- happy paths
def test_clear_question_returns_rows(db):
    llm, chat = make(db, j(action="sql", sql="SELECT COUNT(*) AS n FROM loans", message="Counts loans."))
    reply = chat.send("How many loans are there?")
    assert reply.type == "result"
    assert reply.columns == ["n"] and reply.rows == [[5]]
    assert reply.message == "Counts loans."


def test_ambiguous_question_asks_then_uses_the_answer(db):
    llm, chat = make(
        db,
        j(action="clarify", message="Best by what: amount or count?"),
        j(action="sql", sql="SELECT MAX(amount) AS top FROM loans", message="Largest loan."),
    )
    first = chat.send("Which is the best loan?")
    assert first.type == "clarify" and "Best by what" in first.message
    second = chat.send("by amount")
    assert second.type == "result" and second.rows == [[50.0]]
    # The second LLM call must include the whole conversation so far.
    roles = [m["role"] for m in llm.calls[1]]
    assert roles == ["system", "user", "assistant", "user"]


def test_unanswerable_question(db):
    llm, chat = make(db, j(action="unanswerable", message="There is no employee data."))
    reply = chat.send("Who is the best employee?")
    assert reply.type == "unanswerable" and "employee" in reply.message


# ---------------------------------------------------------------- self-correction
def test_sql_error_is_fed_back_and_retried(db):
    llm, chat = make(
        db,
        j(action="sql", sql="SELECT wrong_col FROM loans", message="x"),
        j(action="sql", sql="SELECT amount FROM loans WHERE loan_id = 1", message="y"),
    )
    reply = chat.send("amount of loan 1")
    assert reply.type == "result" and reply.rows == [[10.0]]
    feedback = llm.calls[1][-1]["content"]
    assert "could not be used" in feedback and "wrong_col" in feedback


def test_unsafe_sql_is_never_executed(db):
    llm, chat = make(
        db,
        j(action="sql", sql="DELETE FROM loans", message="x"),
        j(action="sql", sql="SELECT COUNT(*) FROM loans", message="y"),
    )
    reply = chat.send("remove all loans")
    assert reply.type == "result" and reply.rows == [[5]]
    con = sqlite3.connect(db)
    assert con.execute("SELECT COUNT(*) FROM loans").fetchone()[0] == 5
    con.close()


def test_invalid_json_is_retried(db):
    llm, chat = make(db, "not json at all",
                     j(action="sql", sql="SELECT COUNT(*) FROM loans", message="m"))
    assert chat.send("count loans").type == "result"


def test_gives_up_after_max_attempts(db):
    bad = j(action="sql", sql="SELECT nope FROM loans", message="x")
    llm, chat = make(db, bad, bad, bad, max_attempts=3)
    reply = chat.send("anything")
    assert reply.type == "error"
    assert chat.history == []                    # the failed turn is not kept
    assert len(llm.calls) == 3


def test_empty_clarify_message_is_not_accepted(db):
    llm, chat = make(db, j(action="clarify", message=""),
                     j(action="clarify", message="Which one?"))
    assert chat.send("hmm").message == "Which one?"


# ---------------------------------------------------------------- helpers
def test_parse_model_json_handles_code_fences_and_extra_text():
    assert parse_model_json('```json\n{"a": 1}\n```') == {"a": 1}
    assert parse_model_json('Sure! {"a": 1} Hope that helps') == {"a": 1}
    with pytest.raises(ValueError):
        parse_model_json("[1, 2]")
    with pytest.raises(ValueError):
        parse_model_json("nothing here")


def test_system_prompt_contains_rules_and_schema():
    prompt = build_system_prompt()
    assert '"action": "clarify"' in prompt
    assert "TABLE transactions:" in prompt


def test_missing_api_key_gives_a_clear_error(monkeypatch):
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    monkeypatch.setenv("LLM_PROVIDER", "groq")
    with pytest.raises(LLMError, match="GROQ_API_KEY"):
        make_llm_from_env(load_env=False)


def test_unknown_provider_gives_a_clear_error(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "nonsense")
    with pytest.raises(LLMError, match="Unknown LLM_PROVIDER"):
        make_llm_from_env(load_env=False)


def test_prompt_asks_for_top_five_and_stated_assumptions():
    prompt = build_system_prompt()
    assert "top 5 rows" in prompt
    assert "State every assumption" in prompt
    assert "role = 'owner'" in prompt


def test_failed_llm_call_does_not_leave_a_dangling_user_turn(db):
    class Boom:
        def complete(self, messages):
            raise LLMError("Rate limit reached.")

    chat = Conversation(Retriever(Boom(), db_path=db, allowed_tables={"loans"}))
    with pytest.raises(LLMError):
        chat.send("hello")
    assert chat.history == []


def test_prompt_separates_which_questions_from_single_value_questions_and_vague_terms():
    prompt = build_system_prompt()
    assert "asking WHICH or WHO" in prompt
    assert "single VALUE" in prompt
    assert "could reasonably refer to several things" in prompt
