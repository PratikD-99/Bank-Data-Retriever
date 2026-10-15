"""Tests for the HTTP API, using a scripted fake LLM (no network, no API key)."""
import json
import sqlite3

import pytest
from fastapi.testclient import TestClient

from app.api.main import create_app
from app.core.retriever import Retriever
from app.llm.client import LLMError

ORIGIN = "http://localhost:5500"


class FakeLLM:
    def __init__(self, *replies):
        self.replies = list(replies)
        self.calls = []

    def complete(self, messages):
        self.calls.append([dict(m) for m in messages])
        return self.replies.pop(0)


class BrokenLLM:
    def complete(self, messages):
        raise LLMError("The API key was rejected.")


def j(**kw):
    return json.dumps(kw)


@pytest.fixture()
def db(tmp_path):
    path = tmp_path / "t.db"
    con = sqlite3.connect(path)
    con.execute("CREATE TABLE loans (loan_id INTEGER PRIMARY KEY, amount REAL, status TEXT)")
    con.executemany("INSERT INTO loans VALUES (?, ?, ?)", [(i, i * 10.0, "ok") for i in range(1, 6)])
    con.commit()
    con.close()
    return path


def client_for(db, llm):
    retriever = Retriever(llm, db_path=db, allowed_tables={"loans"})
    return TestClient(create_app(retriever=retriever, origins=[ORIGIN])), llm


def test_health(db):
    client, _ = client_for(db, FakeLLM())
    assert client.get("/health").json() == {"status": "ok"}


def test_first_message_starts_a_session_and_returns_rows(db):
    client, _ = client_for(db, FakeLLM(j(action="sql", sql="SELECT COUNT(*) AS n FROM loans", message="Counts loans.")))
    body = client.post("/chat", json={"message": "how many loans?"}).json()
    assert body["session_id"]
    assert body["reply"]["type"] == "result"
    assert body["reply"]["columns"] == ["n"] and body["reply"]["rows"] == [[5]]


def test_follow_up_with_session_id_keeps_the_conversation(db):
    client, llm = client_for(db, FakeLLM(
        j(action="clarify", message="Best by what?"),
        j(action="sql", sql="SELECT MAX(amount) AS top FROM loans", message="Largest loan."),
    ))
    first = client.post("/chat", json={"message": "best loan"}).json()
    assert first["reply"]["type"] == "clarify"
    second = client.post("/chat", json={"message": "by amount", "session_id": first["session_id"]}).json()
    assert second["session_id"] == first["session_id"]
    assert second["reply"]["rows"] == [[50.0]]
    assert [m["role"] for m in llm.calls[1]] == ["system", "user", "assistant", "user"]


def test_sessions_are_separate(db):
    client, llm = client_for(db, FakeLLM(
        j(action="clarify", message="Q1?"), j(action="clarify", message="Q2?")))
    a = client.post("/chat", json={"message": "one"}).json()
    b = client.post("/chat", json={"message": "two"}).json()
    assert a["session_id"] != b["session_id"]
    assert [m["role"] for m in llm.calls[1]] == ["system", "user"]      # no history from session a


def test_unknown_session_returns_404(db):
    client, _ = client_for(db, FakeLLM())
    r = client.post("/chat", json={"message": "hi", "session_id": "does-not-exist"})
    assert r.status_code == 404


def test_deleted_session_is_gone(db):
    client, _ = client_for(db, FakeLLM(j(action="clarify", message="Q?")))
    sid = client.post("/chat", json={"message": "hi"}).json()["session_id"]
    assert client.delete(f"/sessions/{sid}").status_code == 204
    assert client.post("/chat", json={"message": "again", "session_id": sid}).status_code == 404


@pytest.mark.parametrize("payload", [{"message": ""}, {"message": "x" * 1001}, {}])
def test_invalid_messages_are_rejected(db, payload):
    client, _ = client_for(db, FakeLLM())
    assert client.post("/chat", json=payload).status_code == 422


def test_llm_failure_becomes_502_with_a_readable_message(db):
    client, _ = client_for(db, BrokenLLM())
    r = client.post("/chat", json={"message": "hi"})
    assert r.status_code == 502 and "API key" in r.json()["detail"]


def test_unsafe_sql_never_reaches_the_database_through_the_api(db):
    client, _ = client_for(db, FakeLLM(
        j(action="sql", sql="DELETE FROM loans", message="x"),
        j(action="sql", sql="SELECT COUNT(*) FROM loans", message="y")))
    body = client.post("/chat", json={"message": "delete everything"}).json()
    assert body["reply"]["rows"] == [[5]]


def test_cors_allows_the_frontend_origin_only(db):
    client, _ = client_for(db, FakeLLM())
    ok = client.get("/health", headers={"Origin": ORIGIN})
    assert ok.headers.get("access-control-allow-origin") == ORIGIN
    other = client.get("/health", headers={"Origin": "http://evil.example"})
    assert "access-control-allow-origin" not in other.headers
