"""Convert bank questions to SQL and keep only text in the model conversation."""
import json
import os
from pathlib import Path

from dotenv import load_dotenv

from backend.database import DB_PATH, TABLES, QueryError, UnsafeSQLError, run_query

ROOT = Path(__file__).resolve().parent
DEFAULT_MODEL = "openai/gpt-oss-120b"

INSTRUCTIONS = """You answer questions about a historical bank database by writing SQLite SQL.
You see only the data dictionary, never the result rows.
Return exactly one JSON object in one of these forms:
{"action": "sql", "sql": "SELECT ...", "message": "What this query returns"}
{"action": "clarify", "message": "A short question with possible measures"}
{"action": "unanswerable", "message": "Why the database cannot answer it"}

- Use clarify when the question is ambiguous enough to change the SQL, e.g. "best client".
  Ask one question and offer 2–4 concrete meanings. If the user clarifies, now write the SQL.
- If vague words such as product, offerings, popular or in demand could refer to multiple
  things, ask about relevant options such as card types or loan statuses.
- Use unanswerable when the requested data does not exist, or the user requests a write.
  Suggest relevant questions the database can answer. Never invent data or accept write requests.
- Use a single SELECT (WITH ... SELECT is allowed), valid SQLite syntax, and documented
  tables/columns only. Use readable unique aliases and LIMIT 50 when listing records.
- For WHO/WHICH entity is top, best, highest, most or lowest, show the top five with
  the metric and a stable secondary ordering. For a single VALUE, return a single value.
- Attribute a client's amounts and counts only to accounts they own (dispositions.role
  = 'owner') unless explicitly asked otherwise, to avoid counting an account twice.
- Use the fixed reference date and definitions in the data dictionary.
- State assumptions in message. Describe the query, not the result you haven't seen.
- Return valid JSON, not Markdown or code fences."""
SYSTEM_PROMPT = INSTRUCTIONS + "\n\n" + (ROOT / "schema.md").read_text(encoding="utf-8")


class LLMError(RuntimeError):
    """A provider or configuration problem that is safe to show in the interface."""


def get_completion(messages):
    """Call Groq using its OpenAI-compatible API."""
    import openai
    from openai import OpenAI

    load_dotenv(ROOT / ".env")
    api_key = os.getenv("GROQ_API_KEY", "").strip()
    if not api_key:
        raise LLMError("Set GROQ_API_KEY in backend/.env first.")
    model = os.getenv("LLM_MODEL", "").strip() or DEFAULT_MODEL
    try:
        client = OpenAI(api_key=api_key, base_url="https://api.groq.com/openai/v1",
                        timeout=25, max_retries=0)
        response = client.chat.completions.create(
            model=model, messages=messages, temperature=0,
            response_format={"type": "json_object"},
        )
        return response.choices[0].message.content or ""
    except openai.AuthenticationError as exc:
        raise LLMError("Groq rejected the API key. Check backend/.env.") from exc
    except openai.RateLimitError as exc:
        raise LLMError("Groq rate limit reached. Wait and try again.") from exc
    except openai.NotFoundError as exc:
        raise LLMError("Model unavailable. Set LLM_MODEL to an available Groq model.") from exc
    except openai.OpenAIError as exc:
        raise LLMError("Could not get a response from Groq. Check the connection and settings.") from exc


def ask(question, history, *, complete=get_completion, db_path=DB_PATH):
    """Return SQL results, a clarification, or a refusal; never send rows to Groq."""
    question = question.strip()
    if not question or len(question) > 1000:
        return {"type": "error", "message": "Enter a question of 1 to 1000 characters."}

    user = {"role": "user", "content": question}
    messages = [{"role": "system", "content": SYSTEM_PROMPT}, *history[-20:], user]

    for _ in range(3):
        raw = complete(messages)
        try:
            data = json.loads(raw)
            if not isinstance(data, dict):
                raise ValueError("Expected a JSON object")
            action = data.get("action")
            message = data.get("message", "")
            if not isinstance(message, str):
                raise ValueError("Expected a text message")

            if action in {"clarify", "unanswerable"} and message.strip():
                reply = {"type": action, "message": message}
            elif action == "sql" and isinstance(data.get("sql"), str):
                result = run_query(db_path, data["sql"], TABLES)
                reply = {
                    "type": "result", "message": message or "Query result",
                    "sql": result.sql, "columns": result.columns,
                    "rows": result.rows, "truncated": result.truncated,
                }
            else:
                raise ValueError("Expected a supported action and matching fields")
        except UnsafeSQLError:
            return {"type": "error", "message": "Blocked an unsafe SQL query."}
        except (ValueError, QueryError):
            # Do not include database content or raw database errors in the prompt.
            messages.extend([
                {"role": "assistant", "content": raw},
                {"role": "user", "content": "Invalid JSON or SQL. Check the schema and try again."},
            ])
            continue

        # This is the LLM's original text, NOT the local result or its rows.
        history.extend([user, {"role": "assistant", "content": raw}])
        history[:] = history[-20:]
        return reply

    return {"type": "error", "message": "Could not produce a valid query. Try rephrasing."}
