"""
Core logic: turn a conversation into either a result, a follow-up question,
or an "unanswerable" explanation.

The LLM sees only the question and the schema description, never the data.
Rows are fetched locally by run_query() and returned straight to the caller.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path

from .schema_context import TABLES, build_schema_prompt
from .sql_guard import QueryError, UnsafeSQLError, run_query

DEFAULT_DB = Path(__file__).resolve().parent.parent / "data" / "bank_clean.db"
MAX_HISTORY = 20

INSTRUCTIONS = """You are a careful data assistant that answers questions about a bank database by writing SQL.
You are given the database schema below. You never see the data itself, only the schema.

Reply with ONE JSON object and nothing else, using exactly one of these shapes:

1. {"action": "sql", "sql": "<one SQLite SELECT statement>", "message": "<one sentence saying what the query returns>"}
2. {"action": "clarify", "message": "<one short question for the user>"}
3. {"action": "unanswerable", "message": "<why the database cannot answer this, and what it can answer instead>"}

Rules:
- Use "clarify" when the question is ambiguous in a way that would change the SQL. Typical case: a vague word such as "best", "top", "worst" or "riskiest" with no measure given.
- Do NOT ask when a sensible default exists. For example, "how many clients are there?" needs no clarification.
- Ask only one question at a time. When you can, offer 2 to 4 concrete options inside the question.
- If the user's latest message answers your previous clarifying question, use that answer and write the SQL now. Do not ask again.
- Use "unanswerable" when the question needs data that does not exist in the schema (see the NOTES section).
- SQL rules: exactly one SELECT statement (WITH is allowed), SQLite syntax, only tables and columns from the schema, no semicolons inside the query, add LIMIT 50 to queries that list rows, and use readable column aliases.
- In the "sql" action, "message" describes what the query returns. Do not guess the results, because you will not see them.
- Output valid JSON only: no markdown and no code fences."""


def build_system_prompt() -> str:
    return INSTRUCTIONS + "\n\n" + build_schema_prompt()


@dataclass
class Reply:
    type: str                      # "result" | "clarify" | "unanswerable" | "error"
    message: str = ""
    sql: str | None = None
    columns: list = field(default_factory=list)
    rows: list = field(default_factory=list)
    truncated: bool = False
    history_text: str = ""         # what to store as the assistant's turn

    def to_dict(self) -> dict:
        return {
            "type": self.type, "message": self.message, "sql": self.sql,
            "columns": self.columns, "rows": self.rows, "truncated": self.truncated,
        }


def parse_model_json(raw: str) -> dict:
    """Parse the model's reply into a dict, tolerating code fences or extra text."""
    text = (raw or "").strip()
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text, flags=re.I)
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        match = re.search(r"\{.*\}", text, flags=re.S)
        if not match:
            raise ValueError("no JSON object found")
        try:
            data = json.loads(match.group(0))
        except json.JSONDecodeError as exc:
            raise ValueError(str(exc)) from exc
    if not isinstance(data, dict):
        raise ValueError("the JSON must be an object")
    return data


class Retriever:
    """Stateless: give it a conversation history, get one Reply back."""

    def __init__(self, llm, db_path=DEFAULT_DB, allowed_tables=None,
                 max_attempts: int = 3, max_rows: int = 200):
        self.llm = llm                      # any object with .complete(messages) -> str
        self.db_path = db_path
        self.allowed_tables = set(allowed_tables or TABLES)
        self.max_attempts = max_attempts
        self.max_rows = max_rows
        self.system_prompt = build_system_prompt()

    def ask(self, history: list) -> Reply:
        messages = [{"role": "system", "content": self.system_prompt}] + list(history[-MAX_HISTORY:])

        for _ in range(self.max_attempts):
            raw = self.llm.complete(messages)

            try:
                data = parse_model_json(raw)
            except ValueError as exc:
                problem = f"Your reply was not valid JSON ({exc}). Reply with one JSON object only."
                messages += [{"role": "assistant", "content": raw}, {"role": "user", "content": problem}]
                continue

            action = data.get("action")
            text = str(data.get("message") or "").strip()

            if action in ("clarify", "unanswerable") and text:
                return Reply(type=action, message=text, history_text=raw)

            if action == "sql":
                try:
                    result = run_query(self.db_path, str(data.get("sql") or ""),
                                       self.allowed_tables, self.max_rows)
                except (UnsafeSQLError, QueryError) as exc:
                    problem = f"That SQL could not be used: {exc} Fix it and reply with one JSON object only."
                    messages += [{"role": "assistant", "content": raw}, {"role": "user", "content": problem}]
                    continue
                return Reply(type="result", message=text, sql=result.sql, columns=result.columns,
                             rows=result.rows, truncated=result.truncated, history_text=raw)

            problem = ('Your reply must be a JSON object with "action" set to "sql", "clarify" or '
                       '"unanswerable", and the matching fields. Try again.')
            messages += [{"role": "assistant", "content": raw}, {"role": "user", "content": problem}]

        return Reply(type="error",
                     message="I could not turn that into a working query. Please rephrase it or add detail.")


class Conversation:
    """Keeps the history for one user session."""

    def __init__(self, retriever: Retriever):
        self.retriever = retriever
        self.history: list = []

    def send(self, user_text: str) -> Reply:
        self.history.append({"role": "user", "content": user_text})
        reply = self.retriever.ask(self.history)
        if reply.type == "error":
            self.history.pop()              # do not keep a turn that produced nothing
        else:
            self.history.append({"role": "assistant", "content": reply.history_text})
        return reply
