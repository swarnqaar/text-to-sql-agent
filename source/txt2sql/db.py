"""Read-only SQLite access: guarded execution, schema introspection, CSV import."""
from __future__ import annotations

import io
import re
import sqlite3
import time
from dataclasses import dataclass
from pathlib import Path

from sqlalchemy import create_engine
from sqlalchemy.pool import NullPool

from source.txt2sql.safety import make_authorizer


@dataclass
class QueryResult:
    columns: list[str]
    rows: list[tuple]
    truncated: bool


def _plain(value):
    return f"<{len(value)} bytes>" if isinstance(value, (bytes, bytearray)) else value


def describe_schema(
    db_path: str,
    allowed_tables: set[str] | None = None,
    blocked_columns: frozenset[tuple[str, str]] = frozenset(),
    n_samples: int = 3,
) -> list[dict]:
    """DDL, columns, FKs, row count and (redacted) sample rows for each visible table."""
    con = sqlite3.connect(Path(db_path).resolve().as_uri() + "?mode=ro", uri=True)
    try:
        tables = con.execute(
            "SELECT name, sql FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name"
        ).fetchall()
        result = []
        for name, ddl in tables:
            if allowed_tables is not None and name.lower() not in allowed_tables:
                continue
            cols = con.execute(f'PRAGMA table_info("{name}")').fetchall()
            fks = con.execute(f'PRAGMA foreign_key_list("{name}")').fetchall()
            cur = con.execute(f'SELECT * FROM "{name}" LIMIT {int(n_samples)}')
            headers = [d[0] for d in cur.description]
            hidden = {i for i, h in enumerate(headers) if (name.lower(), h.lower()) in blocked_columns}
            sample = " | ".join(headers) + "\n" + "\n".join(
                " | ".join("[REDACTED]" if i in hidden else str(_plain(v))[:40] for i, v in enumerate(row))
                for row in cur.fetchall()
            )
            result.append({
                "table": name,
                "ddl": ddl or "",
                "columns": [{"name": c[1], "type": c[2] or "", "pk": bool(c[5])} for c in cols],
                "references": sorted({fk[2] for fk in fks}),
                "row_count": con.execute(f'SELECT COUNT(*) FROM "{name}"').fetchone()[0],
                "sample": sample,
            })
        return result
    finally:
        con.close()


class Database:
    """Executes untrusted SQL safely: read-only URI + authorizer + timeout + row cap."""

    def __init__(
        self,
        path: str,
        *,
        max_rows: int = 500,
        timeout_s: float = 10.0,
        allowed_tables: set[str] | None = None,
        blocked_columns: frozenset[tuple[str, str]] = frozenset(),
    ):
        self.path = str(Path(path).resolve())
        if not Path(self.path).is_file():
            raise FileNotFoundError(f"Database not found: {self.path}")
        self.max_rows, self.timeout_s = max_rows, timeout_s
        self.allowed_tables, self.blocked_columns = allowed_tables, blocked_columns
        self._uri = Path(self.path).as_uri() + "?mode=ro"
        self.engine = create_engine("sqlite://", creator=lambda: sqlite3.connect(self._uri, uri=True),
                                    poolclass=NullPool)

    @property
    def fingerprint(self) -> str:
        st = Path(self.path).stat()
        return f"{self.path}:{st.st_size}:{st.st_mtime_ns}"

    def schema(self, n_samples: int = 3) -> list[dict]:
        return describe_schema(self.path, self.allowed_tables, self.blocked_columns, n_samples)

    def execute(self, sql: str) -> QueryResult:
        with self.engine.connect() as conn:
            raw = conn.connection.driver_connection  # arm guards after SQLAlchemy's own init queries
            deadline = time.monotonic() + self.timeout_s
            raw.set_progress_handler(lambda: 1 if time.monotonic() > deadline else 0, 100_000)
            raw.set_authorizer(make_authorizer(self.allowed_tables, self.blocked_columns))
            result = conn.exec_driver_sql(sql)
            cols = list(result.keys())
            rows = [tuple(_plain(v) for v in r) for r in result.fetchmany(self.max_rows + 1)]
        return QueryResult(cols, rows[: self.max_rows], len(rows) > self.max_rows)

    def ping(self) -> bool:
        return self.execute("SELECT 1").rows == [(1,)]


def csv_files_to_db(files: dict[str, bytes], out_path: str) -> str:
    """Turn one or more CSVs into tables of a fresh SQLite database."""
    import pandas as pd

    def clean(s: str) -> str:
        return re.sub(r"\W+", "_", str(s).strip()).strip("_").lower() or "col"

    Path(out_path).parent.mkdir(parents=True, exist_ok=True)
    Path(out_path).unlink(missing_ok=True)
    con = sqlite3.connect(out_path)
    try:
        for fname, data in files.items():
            df = pd.read_csv(io.BytesIO(data))
            df.columns = [clean(c) for c in df.columns]
            table = clean(Path(fname).stem)
            if table[0].isdigit():
                table = "t_" + table
            df.to_sql(table, con, index=False, if_exists="replace")
        con.commit()
    finally:
        con.close()
    return out_path
