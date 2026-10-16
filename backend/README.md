# Backend

Data pipeline, LLM logic, SQL safety layer, and HTTP API for Bank Data Retriever. Run every command below from inside this `backend/` folder.

## Dataset

The **Berka (PKDD'99) financial dataset**: real, anonymized data from a Czech bank, covering 1993-1998. It is downloaded from the public [CTU Prague Relational Learning Repository](https://relational.fel.cvut.cz/dataset/Financial) and is not included in this repository.

| Table (after cleaning) | Rows | Contents |
|---|---|---|
| `districts` | 77 | Region and demographic data per district |
| `accounts` | 4,500 | Bank accounts |
| `clients` | 5,369 | Customers (gender and birth date) |
| `dispositions` | 5,369 | Which client can use which account (owner or authorized user) |
| `cards` | 892 | Credit cards |
| `loans` | 682 | Loans and their repayment status |
| `standing_orders` | 6,471 | Recurring payment orders |
| `transactions` | 1,056,320 | Individual account transactions |

### What the cleaning script changes

`scripts/clean_data.py` builds `data/bank_clean.db` from the raw copy and never modifies the raw file.

- Renames tables and columns to clear English names (`trans` becomes `transactions`, `disps` becomes `dispositions`, `orders` becomes `standing_orders`, and the `A2`-`A16` district columns get descriptive names).
- Translates Czech codes to English words (for example `PRIJEM` becomes `credit`, `SIPO` becomes `household`).
- Converts dates to plain `YYYY-MM-DD` text.
- Decodes gender and birth date from the original `birth_number` field (women have 50 added to the month).
- Converts blank or whitespace-only values to `NULL`.
- Drops the `tkeys` table, which appears to be a prediction label rather than bank data.
- Drops the two unemployment columns, because in the source copy they are rounded to whole numbers.
- Adds primary keys, foreign keys, and indexes.

### Things to know about the data

- **The data is from the 1990s.** Transactions end on 1998-12-31 and loans on 1998-12-08. The system treats 1999-01-01 as "today", so "last year" means 1998.
- **Amounts are never negative.** The `direction` column (`credit` or `debit`) tells money in from money out.
- **There is no employee, sales, or profit data.** Questions that need it are answered with an explanation instead of a guess.

## Setup

**Requirements:** Python 3 (tested with Python 3.13) and an internet connection for the first data download.

```bash
# 1. Clone the repository and enter the backend folder
git clone https://github.com/PratikD-99/Bank-Data-Retriever.git
cd Bank-Data-Retriever/backend

# 2. Create and activate a virtual environment
python -m venv .venv
.venv\Scripts\activate          # Windows
# source .venv/bin/activate     # macOS / Linux

# 3. Install dependencies
pip install -r requirements.txt

# 4. Download the raw data into data/bank.db (a few minutes)
python scripts/load_data.py

# 5. Build the cleaned database data/bank_clean.db
python scripts/clean_data.py
```

If step 4 cannot connect, your network may block port 3306 (common on college and mobile networks). Try a different network.

Step 5 ends with sanity checks (row counts, date ranges, code values). Expected values include 1,056,320 transactions, transaction dates from 1993-01-01 to 1998-12-31, and 682 loans.

## Configuration

Create your settings file and add your own API key:

```bash
copy .env.example .env          # Windows  (cp .env.example .env on macOS / Linux)
```

Open `.env` and set `GROQ_API_KEY` (free keys are available at https://console.groq.com/keys). **Never commit `.env`** and never put a real key in `.env.example`; `.env` is listed in `.gitignore`.

| Setting | Purpose | Default |
|---|---|---|
| `LLM_PROVIDER` | `groq` (hosted) or `ollama` (local) | `groq` |
| `GROQ_API_KEY` | Your Groq key | required for `groq` |
| `LLM_MODEL` | Model name; see the [Groq model list](https://console.groq.com/docs/models) | `openai/gpt-oss-120b` |
| `FRONTEND_ORIGINS` | Addresses the frontend is served from (CORS) | common localhost ports |

Model names change over time. If you get a "model not found" error, pick a current one from the list above.

The code also supports a local model through Ollama (`LLM_PROVIDER=ollama`), since both use the same OpenAI-compatible API. This has not been tested or evaluated yet.

## Run the tests

```bash
python -m pytest
```

The tests use a scripted fake LLM, so they need no network and no API key. They cover the SQL safety layer, the conversation logic, the API, and a check that the database description matches the real `data/bank_clean.db` (those tests are skipped if the database does not exist yet).

## Run the terminal chat

```bash
python -m app.cli
```

Type a question, and `quit` to exit. Use `python -m`, not `python app/cli.py`, because the code is a package.

## Run the API

```bash
uvicorn app.api.main:app --reload --port 8000
```

Interactive documentation is at http://127.0.0.1:8000/docs.

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/health` | Check the server is running |
| `POST` | `/chat` | Send a message; returns a result, a follow-up question, or an explanation |
| `DELETE` | `/sessions/{session_id}` | Forget a conversation |

`POST /chat` takes `{"message": "...", "session_id": "..."}`. Leave out `session_id` to start a new conversation, and send the one from the previous reply to continue it.

```bash
curl -X POST http://127.0.0.1:8000/chat \
  -H "Content-Type: application/json" \
  -d '{"message": "How many clients are there?"}'
```

The reply contains `session_id` and a `reply` with `type` (`result`, `clarify`, `unanswerable`, or `error`), `message`, and for results the `sql`, `columns`, and `rows`.

Current limits: sessions live in memory and are lost on restart, and there is no user login or rate limiting. It is meant for local use and demos.

## Schema description for the LLM

`app/llm/schema_context.py` holds the plain-English description of every table and column, the allowed values of coded columns, table relationships, and notes (reference date, SQLite dialect, what data does not exist). `app/llm/prompts.py` adds the instructions on when to answer, ask, or decline. Print the exact text sent to the LLM:

```bash
python -m app.llm.prompts
```

## Run the evaluation

`evaluation/questions.yaml` holds 31 test questions, each with a trusted gold query where one applies. The questions are split into `dev` (may be used to improve the prompt) and two holdout rounds (run once, never tuned on).

```bash
python -m evaluation.check_gold                  # run the gold queries on your database and check them
python -m evaluation.run_eval --split dev        # run the questions through the system (uses your API quota)
python -m evaluation.run_eval --split holdout2   # also: holdout, all (default)
python -m evaluation.run_eval --provider ollama --model <name>   # compare another model
```

The runner prints a results table (accuracy by group and type, confident wrong answers, unneeded follow-up questions, response time) and saves it in `evaluation/results/` as Markdown and JSON, including every question, the SQL generated, and the reply. Run `check_gold` first: a wrong gold query would blame the system for a mistake in the test.

The results of the runs, with the method and limits, are in [`../docs/EVALUATION.md`](../docs/EVALUATION.md).
