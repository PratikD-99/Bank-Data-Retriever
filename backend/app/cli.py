"""
Terminal chat for trying the retriever. Run from the backend/ folder:

    python -m app.cli
"""
from .config import DB_PATH
from .core.retriever import Conversation, Retriever
from .llm.client import LLMError, make_llm_from_env


def format_table(columns, rows, max_width=28) -> str:
    def cell(v):
        s = "NULL" if v is None else str(v)
        return s if len(s) <= max_width else s[: max_width - 1] + "…"

    body = [[cell(v) for v in row] for row in rows]
    widths = [max(len(str(c)), *(len(r[i]) for r in body)) if body else len(str(c))
              for i, c in enumerate(columns)]
    line = lambda cells: "  ".join(c.ljust(w) for c, w in zip(cells, widths))
    out = [line([str(c) for c in columns]), line(["-" * w for w in widths])]
    out += [line(r) for r in body]
    return "\n".join(out)


def main() -> None:
    if not DB_PATH.exists():
        raise SystemExit(f"{DB_PATH} not found. Run scripts/load_data.py and scripts/clean_data.py first.")
    try:
        llm = make_llm_from_env()
    except LLMError as exc:
        raise SystemExit(str(exc))

    chat = Conversation(Retriever(llm))
    print(f"Bank Data Retriever  (provider: {llm.provider}, model: {llm.model})")
    print("Ask a question about the bank data. Type 'quit' to exit.")

    while True:
        try:
            text = input("\nYou: ").strip()
        except (EOFError, KeyboardInterrupt):
            break
        if not text:
            continue
        if text.lower() in {"quit", "exit"}:
            break

        try:
            reply = chat.send(text)
        except LLMError as exc:
            print(f"\n[error] {exc}")
            continue

        if reply.type == "result":
            print(f"\n{reply.message}")
            print(f"SQL: {reply.sql}\n")
            print(format_table(reply.columns, reply.rows))
            note = f"{len(reply.rows)} row(s)" + (" (more rows exist; showing the first ones)" if reply.truncated else "")
            print(f"\n{note}")
        elif reply.type == "clarify":
            print(f"\nAssistant (needs more detail): {reply.message}")
        else:
            print(f"\nAssistant: {reply.message}")


if __name__ == "__main__":
    main()
