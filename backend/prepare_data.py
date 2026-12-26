"""Download and clean the Berka banking dataset into a local SQLite database."""
import argparse
import sqlite3
from pathlib import Path

import pandas as pd

DATA = Path(__file__).resolve().parent / "data"
RAW = DATA / "bank.db"
CLEAN = DATA / "bank_clean.db"


def download_data():
    """Copy the public CTU financial dataset into a temporary SQLite file."""
    from sqlalchemy import create_engine, inspect

    # Public, read-only guest credentials published by CTU (not a secret).
    source = create_engine(
        "mysql+pymysql://guest:ctu-relational@relational.fel.cvut.cz:3306/Financial_ijs",
        connect_args={"connect_timeout": 20},
    )
    temporary = RAW.with_suffix(".download.tmp")
    temporary.unlink(missing_ok=True)
    destination = create_engine(f"sqlite:///{temporary.as_posix()}")
    try:
        for table in inspect(source).get_table_names():
            first = True
            total = 0
            for chunk in pd.read_sql_table(table, source, chunksize=100_000):
                chunk.to_sql(table, destination, index=False,
                             if_exists="replace" if first else "append")
                first = False
                total += len(chunk)
            print(f"  {table}: {total:,} rows")
    except Exception:
        print("Download failed. Check your connection to the CTU repository (port 3306).")
        raise
    finally:
        source.dispose()
        destination.dispose()
    temporary.replace(RAW)


def clean_data():
    """Translate, rename, normalize and index each of the eight bank tables."""
    temporary = CLEAN.with_suffix(".build.tmp")
    temporary.unlink(missing_ok=True)
    raw = sqlite3.connect(RAW.resolve().as_uri() + "?mode=ro", uri=True)
    out = sqlite3.connect(temporary)
    try:
        def read(table):
            return pd.read_sql(f"SELECT * FROM {table}", raw)


        def to_date(series):
            """'1995-03-24 00:00:00.000000' -> '1995-03-24'"""
            return series.astype(str).str[:10]


        def translate(series, mapping):
            """Strip whitespace, blank -> NULL, translate codes.
            Stops with an error if an unexpected code appears, so nothing is lost silently."""
            s = series.astype("string").str.strip().replace("", pd.NA)
            unknown = set(s.dropna().unique()) - set(mapping)
            if unknown:
                raise ValueError(f"Unmapped codes in column '{series.name}': {unknown}")
            return s.map(mapping).astype(object).where(s.notna(), None)


        # ---------------------------------------------------------------- schema
        out.executescript("""
        PRAGMA foreign_keys = ON;

        CREATE TABLE districts (
            district_id INTEGER PRIMARY KEY,
            district_name TEXT,
            region TEXT,
            inhabitants INTEGER,
            municipalities_under_500 INTEGER,
            municipalities_500_to_1999 INTEGER,
            municipalities_2000_to_9999 INTEGER,
            municipalities_10000_plus INTEGER,
            cities INTEGER,
            urban_inhabitants_pct REAL,
            average_salary REAL,
            entrepreneurs_per_1000 INTEGER,
            crimes_1995 INTEGER,
            crimes_1996 INTEGER
        );

        CREATE TABLE accounts (
            account_id INTEGER PRIMARY KEY,
            district_id INTEGER REFERENCES districts(district_id),
            statement_frequency TEXT,
            opened_date TEXT
        );

        CREATE TABLE clients (
            client_id INTEGER PRIMARY KEY,
            district_id INTEGER REFERENCES districts(district_id),
            gender TEXT,
            birth_date TEXT
        );

        CREATE TABLE dispositions (
            disposition_id INTEGER PRIMARY KEY,
            client_id INTEGER REFERENCES clients(client_id),
            account_id INTEGER REFERENCES accounts(account_id),
            role TEXT
        );

        CREATE TABLE cards (
            card_id INTEGER PRIMARY KEY,
            disposition_id INTEGER REFERENCES dispositions(disposition_id),
            card_type TEXT,
            issued_date TEXT
        );

        CREATE TABLE loans (
            loan_id INTEGER PRIMARY KEY,
            account_id INTEGER REFERENCES accounts(account_id),
            loan_date TEXT,
            amount REAL,
            duration_months INTEGER,
            monthly_payment REAL,
            status TEXT
        );

        CREATE TABLE standing_orders (
            order_id INTEGER PRIMARY KEY,
            account_id INTEGER REFERENCES accounts(account_id),
            recipient_bank TEXT,
            recipient_account TEXT,
            amount REAL,
            purpose TEXT
        );

        CREATE TABLE transactions (
            transaction_id INTEGER PRIMARY KEY,
            account_id INTEGER REFERENCES accounts(account_id),
            transaction_date TEXT,
            direction TEXT,
            operation TEXT,
            amount REAL,
            balance_after REAL,
            purpose TEXT,
            partner_bank TEXT,
            partner_account TEXT
        );
        """)


        def load(df, table):
            df.to_sql(table, out, if_exists="append", index=False, chunksize=50_000)
            print(f"  {table}: {len(df)} rows")


        print(f"Building {temporary} ...")

        # ---------------------------------------------------------------- districts
        d = read("districts")
        # A12 / A13 (unemployment) are dropped: in this copy they are rounded to whole
        # numbers (e.g. Prague shows 0.0), so they are not reliable.
        d = d.rename(columns={
            "id": "district_id", "A2": "district_name", "A3": "region",
            "A4": "inhabitants", "A5": "municipalities_under_500",
            "A6": "municipalities_500_to_1999", "A7": "municipalities_2000_to_9999",
            "A8": "municipalities_10000_plus", "A9": "cities",
            "A10": "urban_inhabitants_pct", "A11": "average_salary",
            "A14": "entrepreneurs_per_1000", "A15": "crimes_1995", "A16": "crimes_1996",
        }).drop(columns=["A12", "A13"])
        load(d, "districts")

        # ---------------------------------------------------------------- accounts
        a = read("accounts")
        a = pd.DataFrame({
            "account_id": a["id"],
            "district_id": a["district_id"],
            "statement_frequency": translate(a["frequency"], {
                "POPLATEK MESICNE": "monthly",
                "POPLATEK TYDNE": "weekly",
                "POPLATEK PO OBRATU": "after_each_transaction",
            }),
            "opened_date": to_date(a["date"]),
        })
        load(a, "accounts")

        # ---------------------------------------------------------------- clients
        c = read("clients")
        bn = c["birth_number"].astype(str).str.strip().str.zfill(6)
        year = 1900 + bn.str[:2].astype(int)
        month = bn.str[2:4].astype(int)
        day = bn.str[4:6].astype(int)
        is_female = month > 50                      # women have 50 added to the month
        month = month.where(~is_female, month - 50)
        c = pd.DataFrame({
            "client_id": c["id"],
            "district_id": c["district_id"],
            "gender": is_female.map({True: "F", False: "M"}),
            "birth_date": pd.to_datetime(
                {"year": year, "month": month, "day": day}).dt.strftime("%Y-%m-%d"),
        })
        load(c, "clients")

        # ---------------------------------------------------------------- dispositions
        p = read("disps")
        p = pd.DataFrame({
            "disposition_id": p["id"],
            "client_id": p["client_id"],
            "account_id": p["account_id"],
            "role": translate(p["type"], {"OWNER": "owner", "DISPONENT": "authorized_user"}),
        })
        load(p, "dispositions")

        # ---------------------------------------------------------------- cards
        k = read("cards")
        k = pd.DataFrame({
            "card_id": k["id"],
            "disposition_id": k["disp_id"],
            "card_type": translate(k["type"], {"classic": "classic", "gold": "gold", "junior": "junior"}),
            "issued_date": to_date(k["issued"]),
        })
        load(k, "cards")

        # ---------------------------------------------------------------- loans
        ln = read("loans")
        ln = pd.DataFrame({
            "loan_id": ln["id"],
            "account_id": ln["account_id"],
            "loan_date": to_date(ln["date"]),
            "amount": ln["amount"],
            "duration_months": ln["duration"],
            "monthly_payment": ln["payments"],
            "status": translate(ln["status"], {
                "A": "finished_paid",        # contract finished, no problems
                "B": "finished_unpaid",      # contract finished, loan not paid
                "C": "running_ok",           # running contract, OK so far
                "D": "running_in_debt",      # running contract, client in debt
            }),
        })
        load(ln, "loans")

        # ---------------------------------------------------------------- orders
        PURPOSE = {
            "POJISTNE": "insurance",
            "SLUZBY": "statement_fee",
            "UROK": "interest_credited",
            "SANKC. UROK": "penalty_interest",
            "SIPO": "household",
            "DUCHOD": "pension",
            "UVER": "loan_payment",
            "LEASING": "leasing",
        }
        o = read("orders")
        o = pd.DataFrame({
            "order_id": o["id"],
            "account_id": o["account_id"],
            "recipient_bank": o["bank_to"].astype("string").str.strip().replace("", pd.NA).astype(object),
            "recipient_account": o["account_to"].astype(str),
            "amount": o["amount"],
            "purpose": translate(o["k_symbol"], PURPOSE),
        })
        load(o, "standing_orders")

        # ---------------------------------------------------------------- transactions
        t = read("trans")
        bank = t["bank"].astype("string").str.strip().replace("", pd.NA)
        t = pd.DataFrame({
            "transaction_id": t["id"],
            "account_id": t["account_id"],
            "transaction_date": to_date(t["date"]),
            "direction": translate(t["type"], {
                "PRIJEM": "credit",
                "VYDAJ": "debit",
                "VYBER": "debit",            # cash withdrawal
            }),
            "operation": translate(t["operation"], {
                "VYBER KARTOU": "card_withdrawal",
                "VKLAD": "cash_deposit",
                "PREVOD Z UCTU": "incoming_bank_transfer",
                "VYBER": "cash_withdrawal",
                "PREVOD NA UCET": "outgoing_bank_transfer",
            }),
            "amount": t["amount"],
            "balance_after": t["balance"],
            "purpose": translate(t["k_symbol"], PURPOSE),
            "partner_bank": bank.astype(object).where(bank.notna(), None),
            "partner_account": t["account"].astype("string").str.strip().replace("", pd.NA).astype(object),
        })
        load(t, "transactions")

        # ---------------------------------------------------------------- indexes
        out.executescript("""
        CREATE INDEX idx_trans_account ON transactions(account_id);
        CREATE INDEX idx_trans_date    ON transactions(transaction_date);
        CREATE INDEX idx_loans_account ON loans(account_id);
        CREATE INDEX idx_loans_date    ON loans(loan_date);
        CREATE INDEX idx_disp_client   ON dispositions(client_id);
        CREATE INDEX idx_disp_account  ON dispositions(account_id);
        CREATE INDEX idx_orders_account ON standing_orders(account_id);
        ANALYZE;
        """)
        out.commit()

        # ---------------------------------------------------------------- sanity checks
        print("\nSanity checks")
        q = lambda s: out.execute(s).fetchall()
        print("transaction dates :", q("SELECT MIN(transaction_date), MAX(transaction_date) FROM transactions"))
        print("loan dates        :", q("SELECT MIN(loan_date), MAX(loan_date) FROM loans"))
        print("birth dates       :", q("SELECT MIN(birth_date), MAX(birth_date) FROM clients"))
        print("gender            :", q("SELECT gender, COUNT(*) FROM clients GROUP BY gender"))
        print("direction         :", q("SELECT direction, COUNT(*) FROM transactions GROUP BY direction"))
        print("operation         :", q("SELECT operation, COUNT(*) FROM transactions GROUP BY operation"))
        print("purpose           :", q("SELECT purpose, COUNT(*) FROM transactions GROUP BY purpose"))
        print("loan status       :", q("SELECT status, COUNT(*) FROM loans GROUP BY status"))
        print("orphan transactions:", q("SELECT COUNT(*) FROM transactions t LEFT JOIN accounts a ON a.account_id = t.account_id WHERE a.account_id IS NULL"))

    finally:
        raw.close()
        out.close()

    # Replace the old cleaned database only after a successful build.
    temporary.replace(CLEAN)
    print(f"Done: {CLEAN}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rebuild", action="store_true",
                        help="Rebuild the cleaned database from the raw copy")
    args = parser.parse_args()
    DATA.mkdir(exist_ok=True)
    if CLEAN.exists() and not args.rebuild:
        print(f"Database already exists: {CLEAN}")
        return
    if not RAW.exists():
        print("Downloading the raw dataset...")
        download_data()
    clean_data()


if __name__ == "__main__":
    main()
