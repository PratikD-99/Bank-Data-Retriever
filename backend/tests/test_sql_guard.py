"""Tests for the SQL safety layer. They use a tiny temporary database, not bank_clean.db."""
import sqlite3

import pytest

from app.db.sql_guard import QueryError, UnsafeSQLError, run_query, validate_sql


@pytest.fixture()
def db(tmp_path):
    path = tmp_path / "test.db"
    con = sqlite3.connect(path)
    con.execute("CREATE TABLE loans (loan_id INTEGER PRIMARY KEY, amount REAL, status TEXT)")
    con.execute("CREATE TABLE secrets (id INTEGER, note TEXT)")
    con.executemany("INSERT INTO loans VALUES (?, ?, ?)", [(i, i * 10.0, "ok") for i in range(1, 11)])
    con.execute("INSERT INTO secrets VALUES (1, 'hidden')")
    con.commit()
    con.close()
    return path


ALLOWED = {"loans"}


# ---------------------------------------------------------------- validate_sql
@pytest.mark.parametrize("sql", [
    "SELECT * FROM loans",
    "select count(*) from loans;",
    "WITH x AS (SELECT 1) SELECT * FROM x",
    "SELECT replace(status, 'o', '0') FROM loans",          # replace() is a normal function
    "SELECT * FROM loans WHERE status = 'delete me'",       # keyword inside a string
    "SELECT * FROM loans -- DROP TABLE loans",              # keyword inside a comment
])
def test_allowed_queries_pass_validation(sql):
    assert validate_sql(sql)


@pytest.mark.parametrize("sql", [
    "",
    "DELETE FROM loans",
    "DROP TABLE loans",
    "UPDATE loans SET amount = 0",
    "INSERT INTO loans VALUES (99, 1, 'x')",
    "PRAGMA table_info(loans)",
    "ATTACH DATABASE 'x.db' AS x",
    "SELECT * FROM loans; DROP TABLE loans",
    "SELECT * FROM loans; SELECT * FROM loans",
    "CREATE TABLE t (a INT)",
])
def test_dangerous_queries_are_rejected(sql):
    with pytest.raises(UnsafeSQLError):
        validate_sql(sql)


def test_trailing_semicolon_is_removed():
    assert validate_sql("SELECT 1;  ") == "SELECT 1"


# ---------------------------------------------------------------- run_query
def test_returns_columns_and_rows(db):
    result = run_query(db, "SELECT loan_id, amount FROM loans ORDER BY loan_id LIMIT 3", ALLOWED)
    assert result.columns == ["loan_id", "amount"]
    assert result.rows == [[1, 10.0], [2, 20.0], [3, 30.0]]
    assert result.truncated is False


def test_rows_are_truncated_at_max_rows(db):
    result = run_query(db, "SELECT * FROM loans", ALLOWED, max_rows=4)
    assert len(result.rows) == 4
    assert result.truncated is True


def test_table_names_are_case_insensitive(db):
    assert run_query(db, "SELECT COUNT(*) FROM LOANS", ALLOWED).rows == [[10]]


def test_unknown_column_raises_query_error(db):
    with pytest.raises(QueryError):
        run_query(db, "SELECT nope FROM loans", ALLOWED)


def test_table_not_in_allowed_list_is_denied(db):
    with pytest.raises(QueryError):
        run_query(db, "SELECT * FROM secrets", ALLOWED)


def test_sqlite_master_is_denied(db):
    with pytest.raises(QueryError):
        run_query(db, "SELECT * FROM sqlite_master", ALLOWED)


def test_database_is_never_modified(db):
    # Even if validation were bypassed, the read-only connection must refuse writes.
    from app.db import sql_guard
    original = sql_guard.validate_sql
    sql_guard.validate_sql = lambda s: s          # simulate a validation bug
    try:
        with pytest.raises(QueryError):
            run_query(db, "DELETE FROM loans", ALLOWED)
    finally:
        sql_guard.validate_sql = original
    con = sqlite3.connect(db)
    assert con.execute("SELECT COUNT(*) FROM loans").fetchone()[0] == 10
    con.close()


def test_slow_query_is_stopped(db):
    slow = ("WITH RECURSIVE c(x) AS (SELECT 1 UNION ALL SELECT x + 1 FROM c WHERE x < 100000000) "
            "SELECT COUNT(*) FROM c")
    with pytest.raises(QueryError):
        run_query(db, slow, ALLOWED, timeout_s=0.3)
