from __future__ import annotations

import sqlite3
from pathlib import Path


def connect_readonly(db_path: str) -> sqlite3.Connection:
    uri = f"file:{Path(db_path).resolve().as_posix()}?mode=ro"
    con = sqlite3.connect(uri, uri=True)
    con.execute("PRAGMA query_only = ON")
    return con


def _quote(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


def get_schema(db_path: str, sample_rows: int = 3) -> list[dict]:
    """Return one dict per table: name, ddl, columns, foreign_keys, samples."""
    con = connect_readonly(db_path)
    try:
        tables = con.execute(
            "SELECT name, sql FROM sqlite_master "
            "WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name"
        ).fetchall()

        schema = []
        for name, ddl in tables:
            q = _quote(name)
            cols = [r[1] for r in con.execute(f"PRAGMA table_info({q})")]
            fks = [
                {"from": r[3], "table": r[2], "to": r[4]}
                for r in con.execute(f"PRAGMA foreign_key_list({q})")
            ]
            cur = con.execute(f"SELECT * FROM {q} LIMIT {int(sample_rows)}")
            samples = [dict(zip(cols, row)) for row in cur.fetchall()]
            schema.append(
                {"name": name, "ddl": ddl, "columns": cols,
                 "foreign_keys": fks, "samples": samples}
            )
        return schema
    finally:
        con.close()


def run_query(db_path: str, sql: str, max_rows: int = 1000) -> tuple[list[str], list[tuple]]:
    """Execute SQL on a read-only connection; return (column_names, rows)."""
    con = connect_readonly(db_path)
    try:
        cur = con.execute(sql)
        cols = [d[0] for d in cur.description] if cur.description else []
        return cols, cur.fetchmany(max_rows)
    finally:
        con.close()


if __name__ == "__main__":
    import sys
    for t in get_schema(sys.argv[1]):
        print(t["name"], t["columns"], t["foreign_keys"])