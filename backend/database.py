"""
Safety layer between the LLM and the database.

Two independent defences, so one mistake cannot cause damage:
1. validate_sql()  - rejects anything that is not a single SELECT / WITH query.
2. run_query()     - opens the database read-only, and installs a SQLite
                     authorizer that only permits reading allowed tables.
                     It also limits rows returned and run time.
"""
import re
import sqlite3
import time
from dataclasses import dataclass, field
from pathlib import Path


DB_PATH = Path(__file__).resolve().parent / "data" / "bank_clean.db"
TABLES = {
    "accounts", "clients", "districts", "dispositions", "cards",
    "loans", "standing_orders", "transactions",
}


class UnsafeSQLError(ValueError):
    """The SQL is not an allowed read-only query."""


class QueryError(RuntimeError):
    """The SQL was allowed but failed to run (bad column, timeout, ...)."""


@dataclass
class QueryResult:
    sql: str
    columns: list = field(default_factory=list)
    rows: list = field(default_factory=list)
    truncated: bool = False


_FORBIDDEN = {
    "INSERT", "UPDATE", "DELETE", "DROP", "ALTER", "CREATE",
    "ATTACH", "DETACH", "PRAGMA", "VACUUM", "REINDEX", "TRUNCATE",
}

# SQLite authorizer action codes (numeric, so this works on every Python version).
_SQLITE_READ = 20
_SQLITE_SELECT = 21
_SQLITE_FUNCTION = 31
_SQLITE_RECURSIVE = 33
_OK, _DENY = 0, 1


def _for_scanning(sql: str) -> str:
    """Remove comments and quoted text so keywords inside them are ignored."""
    sql = re.sub(r"--[^\n]*", " ", sql)
    sql = re.sub(r"/\*.*?\*/", " ", sql, flags=re.S)
    sql = re.sub(r"'(?:[^']|'')*'", "''", sql)
    sql = re.sub(r'"(?:[^"]|"")*"', '""', sql)
    return sql.strip()


def validate_sql(sql: str) -> str:
    """Return the cleaned SQL, or raise UnsafeSQLError."""
    text = (sql or "").strip()
    if not text:
        raise UnsafeSQLError("The query is empty.")

    scan = _for_scanning(text).rstrip(";").strip()
    if ";" in scan:
        raise UnsafeSQLError("Only one statement is allowed.")

    first = re.match(r"[A-Za-z]+", scan)
    if not first or first.group(0).upper() not in {"SELECT", "WITH"}:
        raise UnsafeSQLError("Only SELECT queries are allowed.")

    bad = set(re.findall(r"[A-Za-z_]+", scan.upper())) & _FORBIDDEN
    if bad:
        raise UnsafeSQLError(f"Forbidden keyword(s): {', '.join(sorted(bad))}.")

    return text.rstrip().rstrip(";").rstrip()


def run_query(db_path, sql: str, allowed_tables, max_rows: int = 200,
              timeout_s: float = 10.0) -> QueryResult:
    """Validate and run a query read-only. Raises UnsafeSQLError or QueryError."""
    sql = validate_sql(sql)
    allowed = {t.lower() for t in allowed_tables}

    uri = Path(db_path).resolve().as_uri() + "?mode=ro"
    try:
        con = sqlite3.connect(uri, uri=True)
    except sqlite3.Error as exc:
        raise QueryError("Could not open the cleaned database.") from exc
    try:
        def authorizer(action, arg1, arg2, db_name, source):
            if action == _SQLITE_READ:
                return _OK if (arg1 or "").lower() in allowed else _DENY
            if action == _SQLITE_FUNCTION and (arg2 or "").lower() in {"load_extension", "readfile", "writefile"}:
                return _DENY
            if action in (_SQLITE_SELECT, _SQLITE_FUNCTION, _SQLITE_RECURSIVE):
                return _OK
            return _DENY

        # Reject unexpectedly large values and statements before they consume memory.
        con.setlimit(sqlite3.SQLITE_LIMIT_LENGTH, 2_000_000)
        con.setlimit(sqlite3.SQLITE_LIMIT_SQL_LENGTH, 100_000)
        con.set_authorizer(authorizer)
        deadline = time.monotonic() + timeout_s
        con.set_progress_handler(lambda: 1 if time.monotonic() > deadline else 0, 10_000)

        try:
            cur = con.execute(sql)
            fetched = cur.fetchmany(max_rows + 1)
            columns = [d[0] for d in cur.description] if cur.description else []
        except sqlite3.Error as exc:
            raise QueryError(str(exc)) from exc

        return QueryResult(
            sql=sql,
            columns=columns,
            rows=[list(r) for r in fetched[:max_rows]],
            truncated=len(fetched) > max_rows,
        )
    finally:
        con.close()
