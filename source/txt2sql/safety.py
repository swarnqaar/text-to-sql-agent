

"""SQL safety, in two independent layers.

1. `validate_sql`: text-level guard (single SELECT/WITH statement, no mutating keywords).
2. `make_authorizer`: a SQLite authorizer enforced by the engine itself. It only permits
   reads, optionally restricted to allowed tables and away from blocked columns.
Execution additionally uses a read-only connection (see db.py).
"""
from __future__ import annotations

import re
import sqlite3


class UnsafeSQLError(ValueError):
    pass


FORBIDDEN = re.compile(
    r"\b(DROP|DELETE|UPDATE|INSERT|ALTER|ATTACH|DETACH|CREATE|TRUNCATE|PRAGMA|VACUUM|REINDEX|LOAD_EXTENSION)\b"
    r"|\bREPLACE\s+INTO\b",
    re.IGNORECASE,
)


def _mask(sql: str) -> str:
    """Drop comments and blank out string/identifier literals so keywords inside them are ignored."""
    out, i, n = [], 0, len(sql)
    while i < n:
        c = sql[i]
        if c in "'\"`":
            j = i + 1
            while j < n:
                if sql[j] == c:
                    if j + 1 < n and sql[j + 1] == c:  # escaped quote
                        j += 2
                        continue
                    break
                j += 1
            out.append(c + c)
            i = j + 1
        elif c == "[":
            j = sql.find("]", i + 1)
            out.append("[]")
            i = n if j == -1 else j + 1
        elif sql.startswith("--", i):
            j = sql.find("\n", i)
            out.append(" ")
            i = n if j == -1 else j
        elif sql.startswith("/*", i):
            j = sql.find("*/", i + 2)
            out.append(" ")
            i = n if j == -1 else j + 2
        else:
            out.append(c)
            i += 1
    return "".join(out)


def validate_sql(sql: str) -> str:
    """Return the query ready to run (no trailing ';') or raise UnsafeSQLError."""
    masked = _mask(sql).strip().rstrip(";").strip()
    if not masked:
        raise UnsafeSQLError("Empty query.")
    if ";" in masked:
        raise UnsafeSQLError("Only a single SQL statement is allowed.")
    if not re.match(r"(SELECT|WITH)\b", masked, re.IGNORECASE):
        raise UnsafeSQLError("Only SELECT queries are allowed.")
    hit = FORBIDDEN.search(masked)
    if hit:
        raise UnsafeSQLError(f"Forbidden keyword '{hit.group(0).upper()}' in query.")
    return sql.strip().rstrip(";").strip()


def extract_sql(text: str) -> str:
    text = re.sub(r"<think>.*?</think>", "", text, flags=re.DOTALL).strip()
    m = re.search(r"```(?:sql|sqlite)?\s*(.*?)```", text, re.DOTALL | re.IGNORECASE)
    return (m.group(1) if m else text).strip()


_READ_ONLY_OK = {sqlite3.SQLITE_SELECT, sqlite3.SQLITE_RECURSIVE}
_BLOCKED_FUNCTIONS = {"load_extension"}


def make_authorizer(allowed_tables: set[str] | None, blocked_columns: frozenset[tuple[str, str]]):
    """Build a sqlite3 authorizer callback permitting only reads of allowed tables/columns."""
    ok, deny = sqlite3.SQLITE_OK, sqlite3.SQLITE_DENY

    def authorizer(action, arg1, arg2, _db_name, _source):
        if action in _READ_ONLY_OK:
            return ok
        if action == sqlite3.SQLITE_FUNCTION:
            return deny if (arg2 or "").lower() in _BLOCKED_FUNCTIONS else ok
        if action == sqlite3.SQLITE_READ:
            table, column = (arg1 or "").lower(), (arg2 or "").lower()
            if table.startswith("sqlite_"):
                return deny
            if allowed_tables is not None and table not in allowed_tables:
                return deny
            if (table, column) in blocked_columns:
                return deny
            return ok
        return deny  # every write/DDL/ATTACH/PRAGMA action

    return authorizer