"""
Plain-English description of data/bank_clean.db, used in the LLM prompt.

The LLM only ever sees THIS text (table and column descriptions), never the
rows themselves. Keep it in sync with scripts/clean_data.py; the tests in
tests/test_schema_context.py compare it against the real database.
"""

# The data is from the 1990s, so "today" is a fixed date.
REFERENCE_DATE = "1999-01-01"

TABLES = {
    "districts": {
        "description": "Regions of the country with demographic data. One row per district.",
        "columns": {
            "district_id": "Primary key.",
            "district_name": "Name of the district.",
            "region": "Region the district belongs to.",
            "inhabitants": "Number of inhabitants.",
            "municipalities_under_500": "Number of municipalities with fewer than 500 inhabitants.",
            "municipalities_500_to_1999": "Number of municipalities with 500 to 1999 inhabitants.",
            "municipalities_2000_to_9999": "Number of municipalities with 2000 to 9999 inhabitants.",
            "municipalities_10000_plus": "Number of municipalities with 10000 or more inhabitants.",
            "cities": "Number of cities.",
            "urban_inhabitants_pct": "Percentage (0-100) of inhabitants living in urban areas.",
            "average_salary": "Average salary in the district.",
            "entrepreneurs_per_1000": "Entrepreneurs per 1000 inhabitants.",
            "crimes_1995": "Number of crimes committed in 1995.",
            "crimes_1996": "Number of crimes committed in 1996.",
        },
    },
    "accounts": {
        "description": "Bank accounts. One row per account.",
        "columns": {
            "account_id": "Primary key.",
            "district_id": "District of the branch where the account is held (links to districts).",
            "statement_frequency": "How often statements are issued.",
            "opened_date": "Date the account was opened (YYYY-MM-DD text).",
        },
    },
    "clients": {
        "description": "Bank customers. One row per person. Only gender, birth date and district are stored (no names or addresses).",
        "columns": {
            "client_id": "Primary key.",
            "district_id": "District where the client lives (links to districts).",
            "gender": "Client gender.",
            "birth_date": "Date of birth (YYYY-MM-DD text).",
        },
    },
    "dispositions": {
        "description": "Links clients to accounts. A client can be linked to several accounts, and an account can have an owner plus authorized users.",
        "columns": {
            "disposition_id": "Primary key.",
            "client_id": "The client (links to clients).",
            "account_id": "The account (links to accounts).",
            "role": "Whether the client owns the account or is an authorized user.",
        },
    },
    "cards": {
        "description": "Payment cards. A card belongs to a disposition (a client-account link), not directly to an account.",
        "columns": {
            "card_id": "Primary key.",
            "disposition_id": "The client-account link the card belongs to (links to dispositions).",
            "card_type": "Card category.",
            "issued_date": "Date the card was issued (YYYY-MM-DD text).",
        },
    },
    "loans": {
        "description": "Loans granted to accounts. One row per loan.",
        "columns": {
            "loan_id": "Primary key.",
            "account_id": "Account the loan was granted to (links to accounts).",
            "loan_date": "Date the loan was granted (YYYY-MM-DD text).",
            "amount": "Loan amount.",
            "duration_months": "Loan duration in months.",
            "monthly_payment": "Monthly repayment amount.",
            "status": "Repayment status of the loan.",
        },
    },
    "standing_orders": {
        "description": "Recurring payment orders set up on accounts (for example monthly household payments).",
        "columns": {
            "order_id": "Primary key.",
            "account_id": "Account that pays (links to accounts).",
            "recipient_bank": "Code of the recipient's bank.",
            "recipient_account": "Recipient account number.",
            "amount": "Amount of each payment.",
            "purpose": "What the payment is for. NULL means not specified.",
        },
    },
    "transactions": {
        "description": "Individual money movements on accounts. The largest table (about 1 million rows).",
        "columns": {
            "transaction_id": "Primary key.",
            "account_id": "Account the transaction belongs to (links to accounts).",
            "transaction_date": "Date of the transaction (YYYY-MM-DD text).",
            "direction": "'credit' means money came in, 'debit' means money went out.",
            "operation": "How the transaction was made. NULL for interest credits.",
            "amount": "Transaction amount. ALWAYS positive; use direction to tell in from out.",
            "balance_after": "Account balance right after this transaction.",
            "purpose": "What the transaction was for. NULL means not specified.",
            "partner_bank": "Code of the other party's bank, if any.",
            "partner_account": "Other party's account number, if any.",
        },
    },
}

# Allowed values for coded columns (checked against the real data in the tests).
VALUES = {
    ("accounts", "statement_frequency"): ["monthly", "weekly", "after_each_transaction"],
    ("clients", "gender"): ["F", "M"],
    ("dispositions", "role"): ["owner", "authorized_user"],
    ("cards", "card_type"): ["classic", "gold", "junior"],
    ("loans", "status"): ["finished_paid", "finished_unpaid", "running_ok", "running_in_debt"],
    ("standing_orders", "purpose"): ["household", "insurance", "leasing", "loan_payment"],
    ("transactions", "direction"): ["credit", "debit"],
    ("transactions", "operation"): [
        "card_withdrawal", "cash_deposit", "cash_withdrawal",
        "incoming_bank_transfer", "outgoing_bank_transfer",
    ],
    ("transactions", "purpose"): [
        "household", "insurance", "interest_credited", "loan_payment",
        "penalty_interest", "pension", "statement_fee",
    ],
}

# Meaning of some coded values, shown to the LLM next to the value list.
VALUE_MEANINGS = {
    ("loans", "status"): {
        "finished_paid": "contract finished, paid back fully",
        "finished_unpaid": "contract finished, loan was not paid back",
        "running_ok": "contract still running, payments OK so far",
        "running_in_debt": "contract still running, client is in debt",
    },
    ("transactions", "purpose"): {
        "household": "household payment",
        "insurance": "insurance payment",
        "interest_credited": "interest paid by the bank into the account",
        "loan_payment": "loan repayment",
        "penalty_interest": "penalty interest charged for a negative balance",
        "pension": "pension payment received",
        "statement_fee": "fee for account statements",
    },
    ("transactions", "operation"): {
        "incoming_bank_transfer": "collection from another bank",
        "outgoing_bank_transfer": "remittance to another bank",
    },
}

RELATIONSHIPS = [
    "accounts.district_id -> districts.district_id",
    "clients.district_id -> districts.district_id",
    "dispositions.client_id -> clients.client_id",
    "dispositions.account_id -> accounts.account_id",
    "cards.disposition_id -> dispositions.disposition_id",
    "loans.account_id -> accounts.account_id",
    "standing_orders.account_id -> accounts.account_id",
    "transactions.account_id -> accounts.account_id",
]

NOTES = [
    "The database is SQLite. Write SQLite SQL and only SELECT statements.",
    f"'Today' is {REFERENCE_DATE}, because the data is from the 1990s. "
    "Transactions end on 1998-12-31, loans end on 1998-12-08, accounts were opened up to 1997-12-29. "
    "'Last month' means 1998-12-01 up to but not including 1999-01-01. "
    "'Last year' means 1998. 'Last quarter' means 1998-10-01 up to but not including 1999-01-01.",
    "All dates are text in YYYY-MM-DD format. Filter with >= and < on the full date, "
    "and group by month with strftime('%Y-%m', column).",
    "transactions.amount is never negative. For money in use direction = 'credit', for money out use direction = 'debit'.",
    "NULL in transactions.purpose, transactions.operation or standing_orders.purpose means the value was not specified.",
    "The current balance of an account is balance_after of its most recent transaction.",
    "To go from a client to their accounts, join clients -> dispositions -> accounts. "
    "The owner of an account is the disposition with role = 'owner'.",
    "A client's age at a date is computed from birth_date.",
    "The currency of amounts is not documented; do not mention a currency symbol.",
    "This database has NO data on: employees or staff, sales, profit or revenue, interest rates on loans, "
    "client names or addresses. If a question needs any of these, it cannot be answered from this data.",
]


def build_schema_prompt() -> str:
    """Return the full database description as text for the LLM prompt."""
    lines = ["DATABASE SCHEMA", ""]
    for table, info in TABLES.items():
        lines.append(f"TABLE {table}: {info['description']}")
        for column, text in info["columns"].items():
            line = f"  - {column}: {text}"
            allowed = VALUES.get((table, column))
            if allowed:
                meanings = VALUE_MEANINGS.get((table, column), {})
                parts = [f"{v} ({meanings[v]})" if v in meanings else v for v in allowed]
                line += " Allowed values: " + "; ".join(parts) + "."
            lines.append(line)
        lines.append("")
    lines.append("RELATIONSHIPS")
    lines.extend(f"  - {r}" for r in RELATIONSHIPS)
    lines.append("")
    lines.append("NOTES")
    lines.extend(f"  - {n}" for n in NOTES)
    return "\n".join(lines)


if __name__ == "__main__":
    print(build_schema_prompt())
