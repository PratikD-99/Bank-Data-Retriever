"""
Download the Berka / PKDD'99 financial dataset from the public CTU Prague
Relational Learning Repository and save it as a local SQLite file (data/bank.db).

The server login below is the public read-only guest account published by the
repository, so it is safe to keep in the code. It is NOT a secret.

Run from anywhere:  python scripts/load_data.py
"""
from pathlib import Path

import pandas as pd
from sqlalchemy import create_engine, inspect

HOST = "relational.fel.cvut.cz"
PORT = 3306
USER = "guest"
PASSWORD = "ctu-relational"      # public guest password from the repository docs
DATABASE = "Financial_ijs"

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
DATA.mkdir(exist_ok=True)
RAW = DATA / "bank.db"

src = create_engine(f"mysql+pymysql://{USER}:{PASSWORD}@{HOST}:{PORT}/{DATABASE}")
dst = create_engine(f"sqlite:///{RAW.as_posix()}")

try:
    tables = inspect(src).get_table_names()
except Exception as exc:
    raise SystemExit(
        f"Could not connect to {HOST}:{PORT}.\n"
        "Check your internet connection. Some college or mobile networks block port 3306; "
        "try another network.\n"
        f"Details: {exc}"
    )

print(f"Connected. Found {len(tables)} tables. Copying to {RAW} ...")
for table in tables:
    first, total = True, 0
    # Read in chunks: the 'trans' table has over a million rows.
    for chunk in pd.read_sql_table(table, src, chunksize=100_000):
        chunk.to_sql(table, dst, index=False, if_exists="replace" if first else "append")
        first = False
        total += len(chunk)
    print(f"  {table}: {total} rows")

print("Done. Next: python scripts/clean_data.py")
