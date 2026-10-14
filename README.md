# Bank Data Retriever

Ask questions about a bank database in plain English. The backend sends your question to an LLM, the LLM writes SQL, the SQL runs read-only on the database, and the result comes back. If a question is unclear (for example, *"who is the best client?"*), the system asks a follow-up question instead of guessing.

> **Status: work in progress.** The data pipeline is done. The LLM backend and frontend are being built. See the [roadmap](#roadmap).

The project has two separate parts that talk to each other over HTTP:

| Part | Folder | Role |
|---|---|---|
| Backend | [`backend/`](backend/) | Data pipeline, database, LLM calls, SQL safety checks, API (FastAPI, planned) |
| Frontend | `frontend/` (planned) | Chat page in the browser. Calls the backend API only |

## How it works (planned)

```
Browser  ->  Frontend (static chat page)  ->  Backend API (FastAPI)  ->  Groq API (LLM)
                                                      |
                                              backend/data/bank_clean.db
                                              (SQLite, read-only)
```

1. The user types a question in the chat page.
2. The frontend sends the question and conversation to the backend API.
3. The backend sends them to the LLM with a description of the database.
4. The LLM replies with either a SQL query or a follow-up question.
5. SQL is checked (`SELECT` only), run on a read-only connection, and the rows are returned together with the SQL that was used.
6. A follow-up question is shown as a normal chat message, and the user's reply continues the conversation.

The API key exists only in the backend. The frontend never sees it.

## Project structure

```
bank-text-to-sql/
├── README.md                 # this file: overview
├── .gitignore
├── backend/
│   ├── README.md             # backend setup, dataset, data pipeline
│   ├── requirements.txt
│   ├── .env.example          # template for the API key
│   ├── data/                 # databases are created here (not committed)
│   └── scripts/
│       ├── load_data.py      # download raw data -> backend/data/bank.db
│       └── clean_data.py     # clean it          -> backend/data/bank_clean.db
└── frontend/                 # planned
```

## Quick start

Setup for the data pipeline and backend is in [`backend/README.md`](backend/README.md). Frontend instructions will be added when it exists.

## Roadmap

- [x] Download the dataset into SQLite
- [x] Clean the data and rename tables and columns
- [ ] Schema description for the LLM
- [ ] Core function: question in, then SQL result or follow-up question
- [ ] Read-only safety check (`SELECT` only)
- [ ] FastAPI backend with conversation history
- [ ] Frontend chat page (separate from the backend)
- [ ] Evaluation set with accuracy results
- [ ] Demo recording

## Data source and citation

Real, anonymized data from a Czech bank (Berka / PKDD'99 financial dataset), obtained from the CTU Prague Relational Learning Repository.

- Berka, Petr (1999). *Workshop notes on Discovery Challenge PKDD'99.*
- Motl, Jan and Schulte, Oliver. *The CTU Prague Relational Learning Repository.* arXiv:1511.03086. https://relational.fel.cvut.cz/

Check the repository's terms before reusing or redistributing the data.
