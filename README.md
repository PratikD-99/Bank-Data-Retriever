# Bank Data Retriever

**Ask a bank database questions in plain English. It asks back when your question is unclear.**

The backend sends your question to an LLM, the LLM writes SQL, the SQL runs read-only on a local database, and the result comes back. If a question is vague (for example, *"who is the best client?"*), the system asks which measure you mean instead of guessing. If the database cannot answer a question (for example, *"who is the best employee?"*), it says so.

> **Status: work in progress.** The data pipeline, the LLM backend, the SQL safety layer, the HTTP API, and the chat frontend are working. The accuracy evaluation is next. See the [roadmap](#roadmap).

## Example

```
You: who is the best client
Assistant (needs more detail): Which metric should define "best" client? Options: highest
  current balance, most total transaction amount, most loans fully repaid, or most accounts owned.

You: most total transactions
Returns the top clients by total transaction amount.
SQL: SELECT ... FROM clients c JOIN dispositions d ... GROUP BY c.client_id ORDER BY ... LIMIT 5
```

The system prints the SQL it ran, so every answer can be checked.

## How it works

```
Browser  ->  Frontend (static chat page)  ->  Backend API (FastAPI)  ->  LLM (Groq)
                                             |
                                     backend/data/bank_clean.db
                                     (SQLite, opened read-only)
```

1. The user sends a message to the API.
2. The backend sends the conversation and a description of the database to the LLM.
3. The LLM replies with SQL, a follow-up question, or an explanation that the data does not exist.
4. SQL is validated, then run on a read-only connection. The rows go straight back to the user.
5. A follow-up question is shown as a normal chat message, and the user's reply continues the conversation.

### What the LLM sees

Only the user's question and a plain-English description of the tables and columns. It never receives the database rows, so the data stays on your machine. The one-line description shown with each result is written by the LLM before it sees any data.

### Safety

The LLM's output is treated as untrusted. Two independent layers protect the database:

1. **Validation:** only a single `SELECT` (or `WITH ... SELECT`) is accepted. Everything else is rejected before it reaches the database.
2. **Read-only execution:** the database is opened read-only, with a SQLite authorizer that allows reading only the known tables. A row limit and a time limit stop runaway queries.

If generated SQL fails, the error is sent back to the LLM and it retries, up to three attempts.

## Project Structure

```
Bank-Data-Retriever/
├── README.md                  # this file
├── .gitignore
├── backend/                   # data pipeline, LLM logic, API (see backend/README.md)
│   ├── app/
│   │   ├── api/               # FastAPI routes, request schemas, sessions
│   │   ├── core/              # conversation logic (retriever)
│   │   ├── llm/               # LLM client, prompts, database description
│   │   ├── db/                # SQL safety layer
│   │   ├── cli.py             # terminal chat
│   │   └── config.py
│   ├── scripts/               # load_data.py, clean_data.py
│   ├── tests/
│   ├── data/                  # databases are created here (not committed)
│   ├── requirements.txt
│   └── .env.example
└── frontend/                  # chat page (plain HTML/CSS/JS) that calls the API
    ├── index.html
    ├── style.css
    ├── app.js
    └── README.md
```

The backend and the frontend are separate parts that talk to each other over HTTP. The API key exists only in the backend.

## Quick start

1. Set up the data and the backend: [`backend/README.md`](backend/README.md)
2. Start the backend API and the chat page: [`frontend/README.md`](frontend/README.md)

## Roadmap

- [x] Download the dataset into SQLite
- [x] Clean the data and rename tables and columns
- [x] Schema description for the LLM, with tests against the real database
- [x] Core logic: question in, then a result, a follow-up question, or "unanswerable"
- [x] Read-only SQL safety layer
- [x] HTTP API with one conversation per session
- [x] Frontend chat page (separate from the backend)
- [ ] Evaluation set with measured accuracy
- [ ] Compare the hosted model with a local model
- [ ] Demo recording

## Data source and citation

Real, anonymized data from a Czech bank (Berka / PKDD'99 financial dataset), obtained from the CTU Prague Relational Learning Repository.

- Berka, Petr (1999). *Workshop notes on Discovery Challenge PKDD'99.*
- Motl, Jan and Schulte, Oliver. *The CTU Prague Relational Learning Repository.* arXiv:1511.03086. https://relational.fel.cvut.cz/

Check the repository's terms before reusing or redistributing the data.
