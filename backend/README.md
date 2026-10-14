# Backend

Data pipeline, database, and (planned) API for the Bank Text-to-SQL project. All commands below are run from inside this `backend/` folder.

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

- **The data is from the 1990s.** Transactions end on 1998-12-31 and loans on 1998-12-08. For relative dates such as "last month" the system will use a fixed reference date instead of today's date.
- **Amounts are never negative.** Use the `direction` column (`credit` or `debit`) to tell money in from money out.
- **There is no employee, sales, or profit data.** The dataset has clients, accounts, loans, cards, and transactions only.

## Setup

**Requirements:** Python 3 (tested with Python `<fill in your version>`) and an internet connection for the first download.

```bash
# 1. Clone the repository and enter the backend folder
git clone <your-repo-url>
cd bank-text-to-sql/backend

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

Step 5 ends with a set of sanity checks (row counts, date ranges, code values). Expected values include 1,056,320 transactions, transaction dates from 1993-01-01 to 1998-12-31, and 682 loans.

## Configuration (needed once the LLM backend is added)

```bash
copy .env.example .env          # Windows  (cp .env.example .env on macOS / Linux)
```

Open `.env` and add your own Groq API key. Never commit `.env`; it is listed in `.gitignore`.
