"""
Checks that app/schema_context.py matches the real database.

Run from the backend/ folder:   python -m pytest
Requires data/bank_clean.db (run scripts/clean_data.py first).
"""
import sqlite3
from pathlib import Path

import pytest

from app.llm.schema_context import TABLES, VALUES, build_schema_prompt

DB_PATH = Path(__file__).resolve().parent.parent / "data" / "bank_clean.db"

pytestmark = pytest.mark.skipif(
    not DB_PATH.exists(), reason="data/bank_clean.db not found; run scripts/clean_data.py first"
)


@pytest.fixture(scope="module")
def con():
    connection = sqlite3.connect(f"file:{DB_PATH.as_posix()}?mode=ro", uri=True)
    yield connection
    connection.close()


def test_documented_tables_match_database(con):
    real = {r[0] for r in con.execute(
        "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'")}
    assert set(TABLES) == real


@pytest.mark.parametrize("table", list(TABLES))
def test_documented_columns_match_database(con, table):
    real = {r[1] for r in con.execute(f"PRAGMA table_info({table})")}
    assert set(TABLES[table]["columns"]) == real


@pytest.mark.parametrize("table,column", list(VALUES))
def test_documented_values_cover_database(con, table, column):
    found = {r[0] for r in con.execute(f"SELECT DISTINCT {column} FROM {table}") if r[0] is not None}
    assert found <= set(VALUES[(table, column)]), f"undocumented values: {found - set(VALUES[(table, column)])}"


def test_prompt_mentions_every_table():
    prompt = build_schema_prompt()
    for table in TABLES:
        assert f"TABLE {table}:" in prompt
