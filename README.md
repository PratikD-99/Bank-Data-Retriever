# Bank Data Retriever

Ask questions about a historical bank dataset in plain English. A Groq LLM converts the question into SQLite SQL, and Streamlit displays the query, its actual results, and a chart when suitable.

## Features

- Natural-language-to-SQL and follow-up clarification for vague questions.
- Honest refusal when the available data cannot answer a question.
- Local, read-only database execution with a table allowlist, 200-row display cap and query timeout.
- Generated SQL, result tables, CSV export and basic charts.
- An evaluation set of 31 questions, including SQL correctness, ambiguity and safety cases.

## Dataset

The Berka / PKDD'99 financial dataset contains anonymized records from a Czech bank (1993–1998).

| Cleaned table | Records in the original full dataset |
|---|---:|
| Transactions | 1,056,320 |
| Clients | 5,369 |
| Accounts | 4,500 |
| Dispositions | 5,369 |
| Districts | 77 |
| Cards | 892 |
| Loans | 682 |
| Standing orders | 6,471 |

The data preparation script imports the original tables from the public CTU repository, converts dates and coded values, handles missing codes, decodes client birth dates and gender, drops unreliable fields, and creates keys and indexes.

The reference date is fixed at **1999-01-01**. "Last year" means 1998. The dataset does not contain employee details, profit, client names or loan interest rates.

## How it works

```text
Question + database schema → Groq → JSON response
                                    ├── Clarification
                                    ├── Unanswerable
                                    └── SQL → read-only SQLite → result
```

The database rows stay local. Only the question, model conversation text and data dictionary go to the LLM. SQL is treated as untrusted even if the LLM claims it is safe.

## Project structure

```text
Bank-Data-Retriever/
├── app.py                    # Streamlit
├── backend/
│   ├── prepare_data.py       # Download and clean the dataset
│   ├── database.py           # Validate and execute SQL locally
│   ├── llm.py                # Groq and conversation logic
│   ├── schema.md             # Data dictionary
│   ├── evaluate.py           # Evaluation runner
│   ├── questions.yaml        # Reference questions and SQL
│   ├── test_database.py      # Offline tests
│   ├── .env.example          # Configuration template
│   └── data/                 # Local bank.db / bank_clean.db (ignored by Git)
├── requirements.txt
├── .gitignore
└── README.md
```

## Run locally

Requires **Python 3.11 or newer**.

From the repository root:

```bash
python -m venv .venv
```

Activate the environment (Windows PowerShell):

```powershell
.\.venv\Scripts\Activate.ps1
```

macOS/Linux:

```bash
source .venv/bin/activate
```

Install dependencies:

```bash
python -m pip install -r requirements.txt
```

Create `backend/.env` from `backend/.env.example` **only if it does not already exist**. Add your Groq API key locally:

```ini
GROQ_API_KEY=your_key_here
LLM_MODEL=openai/gpt-oss-120b
```

Never commit your real API key. If the model changes, set `LLM_MODEL` to a model available on your Groq account.

Prepare the database:

```bash
python backend/prepare_data.py
```

This skips preparation if your existing `backend/data/bank_clean.db` is present. Otherwise it uses the raw local database or downloads it first. The download requires access to the CTU server on port 3306. Use `--rebuild` to rebuild the cleaned copy from the existing raw data.

Start the application:

```bash
python -m streamlit run app.py
```

## Evaluation and testing

```bash
python -m pytest -q
python -m backend.evaluate --split all --gold-only
python -m backend.evaluate --split dev --limit 3
python -m backend.evaluate --split all
```

The offline tests do not require an API key or the real banking database. The gold-only command checks the reference SQL on the prepared dataset. Live evaluation uses your Groq quota and writes `evaluation_results.csv` locally.

Historical results from the original FastAPI version (Groq / openai/gpt-oss-120b; 2026-10-16):

| Question split | Passed |
|---|---:|
| Development | 17/17 |
| First holdout | 7/8 |
| Second holdout | 6/6 |

These are **historical scores, not results of the simplified version**. The first holdout was scored before a prompt change. The same 31 questions are retained as a regression set; a fresh holdout is needed to measure generalization.

## Limitations

This is a local portfolio demonstration, not a production banking system. The LLM may generate incorrect SQL; inspect the SQL and assumptions. The dataset is historical and cannot answer current banking questions or predict creditworthiness.

## Data source

Berka, P. (1999). *Workshop notes on Discovery Challenge PKDD'99.* Dataset accessed through the [CTU Prague Relational Learning Repository](https://relational.fel.cvut.cz/dataset/Financial). Check its terms before redistributing the data. The local database files are not included in this repository.
