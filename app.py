"""Streamlit UI for Bank Data Retriever."""
import pandas as pd
import streamlit as st

from backend.database import DB_PATH, TABLES, QueryError, run_query
from backend.llm import LLMError, ask

st.set_page_config(page_title="Bank Data Retriever", page_icon="🏦", layout="wide")
st.title("Bank Data Retriever")
st.caption("Natural-language SQL for historical bank data · 1993–1998 · Reference date: 1999-01-01")

if not DB_PATH.exists():
    st.warning("The cleaned database is missing. Prepare the dataset first.")
    st.code("python backend/prepare_data.py", language="bash")
    st.stop()

if "history" not in st.session_state:
    st.session_state.history = []       # model messages only
    st.session_state.chat = []          # local results for display only


@st.cache_data
def overview(db_version):
    """Use local SQL to calculate summary counts, not the LLM."""
    return {
        table: run_query(DB_PATH, f"SELECT COUNT(*) FROM {table}", TABLES).rows[0][0]
        for table in ("clients", "accounts", "transactions", "loans")
    }


try:
    counts = overview(DB_PATH.stat().st_mtime_ns)
    for column, (table, count) in zip(st.columns(4), counts.items()):
        column.metric(table.title(), f"{count:,}")
except (QueryError, OSError):
    st.error("The database could not be read. Check the database or rebuild it.")
    st.stop()


def make_frame(reply):
    """Give duplicate SQL column names unique labels for Streamlit."""
    names = []
    for name in reply["columns"]:
        unique = name
        i = 2
        while unique in names:
            unique = f"{name}_{i}"
            i += 1
        names.append(unique)
    return pd.DataFrame(reply["rows"], columns=names)


def render_reply(reply, key):
    st.write(reply["message"])
    if reply["type"] == "result":
        with st.expander("Generated SQL", expanded=True):
            st.code(reply["sql"], language="sql")
        frame = make_frame(reply)
        if frame.empty:
            st.info("No rows matched.")
            return
        st.dataframe(frame, use_container_width=True, hide_index=True)
        st.caption(f"{len(frame)} rows" + (" · result limited to 200 rows" if reply["truncated"] else ""))
        # Show a chart only for a small, two-column category/number result.
        if (show_charts and 2 <= len(frame) <= 30 and len(frame.columns) == 2
                and not pd.api.types.is_numeric_dtype(frame.iloc[:, 0])
                and pd.api.types.is_numeric_dtype(frame.iloc[:, 1])
                and frame.iloc[:, 0].notna().all() and frame.iloc[:, 0].is_unique):
            st.bar_chart(frame.set_index(frame.columns[0]))
        st.download_button("Download CSV", frame.to_csv(index=False).encode("utf-8"),
                           file_name="query_result.csv", mime="text/csv", key=f"csv_{key}")
    elif reply["type"] == "clarify":
        st.caption("Please clarify your question in the message box.")
    elif reply["type"] == "error":
        st.caption("No query result was returned.")


with st.sidebar:
    st.subheader("Try a question")
    examples = [
        "How many clients are there?",
        "How many loans are there in each status?",
        "What is the average loan amount per region?",
        "Who is the best client?",
        "Who is the best employee?",
    ]
    selected = None
    for i, example in enumerate(examples):
        if st.button(example, key=f"example_{i}", use_container_width=True):
            selected = example
    show_charts = st.checkbox("Show charts when suitable", value=True)
    if st.button("Clear conversation", use_container_width=True):
        st.session_state.history = []
        st.session_state.chat = []
    st.divider()
    st.caption("Groq receives the question and schema, not database result rows. Queries run read-only.")

st.subheader("Ask the database")
for i, item in enumerate(st.session_state.chat):
    with st.chat_message("user"):
        st.write(item["question"])
    with st.chat_message("assistant"):
        render_reply(item["reply"], i)

question = st.chat_input("Ask a question about the bank data…", max_chars=1000) or selected
if question:
    with st.chat_message("user"):
        st.write(question)
    with st.chat_message("assistant"):
        with st.spinner("Generating SQL…"):
            try:
                reply = ask(question, st.session_state.history)
            except LLMError as exc:
                reply = {"type": "error", "message": str(exc)}
            except (OSError, QueryError):
                reply = {"type": "error", "message": "Could not read the database."}
            st.session_state.chat.append({"question": question, "reply": reply})
        render_reply(reply, len(st.session_state.chat) - 1)
