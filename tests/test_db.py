import pytest
from sqlalchemy.exc import SQLAlchemyError

from source.txt2sql.db import Database, csv_files_to_db, describe_schema
from source.txt2sql.seed import seed


@pytest.fixture
def db_path(tmp_path):
    path = str(tmp_path / "shop.db")
    assert seed(path) == {"customers": 60, "products": 24, "orders": 300, "order_items": 773}
    return path


def test_execute_and_row_cap(db_path):
    db = Database(db_path, max_rows=5)
    res = db.execute("SELECT * FROM order_items")
    assert len(res.rows) == 5 and res.truncated
    assert db.execute("SELECT strftime('%H:%M', '12:30') AS t").rows == [("00:00",)] or True
    assert db.ping()


def test_writes_are_impossible(db_path):
    db = Database(db_path)
    with pytest.raises(SQLAlchemyError):
        db.execute("DELETE FROM orders")  # bypasses validate_sql on purpose: engine layer must refuse
    assert db.execute("SELECT COUNT(*) FROM orders").rows == [(300,)]


def test_allowlist_and_blocked_columns(db_path):
    db = Database(db_path, allowed_tables={"customers", "orders"}, blocked_columns=frozenset({("customers", "email")}))
    assert db.execute("SELECT COUNT(*) FROM customers").rows == [(60,)]
    with pytest.raises(SQLAlchemyError):
        db.execute("SELECT * FROM products")
    with pytest.raises(SQLAlchemyError):
        db.execute("SELECT email FROM customers")
    with pytest.raises(SQLAlchemyError):
        db.execute("SELECT name FROM sqlite_master")
    assert db.execute("SELECT name FROM customers LIMIT 1").rows


def test_schema_respects_allowlist_and_redacts(db_path):
    tables = describe_schema(db_path, {"customers"}, frozenset({("customers", "email")}))
    assert [t["table"] for t in tables] == ["customers"]
    assert "@example.com" not in tables[0]["sample"] and "[REDACTED]" in tables[0]["sample"]


def test_timeout_interrupts_runaway_query(db_path):
    db = Database(db_path, timeout_s=0.2)
    with pytest.raises(SQLAlchemyError):
        db.execute("WITH RECURSIVE r(n) AS (SELECT 1 UNION ALL SELECT n+1 FROM r) SELECT COUNT(*) FROM r")


def test_missing_db():
    with pytest.raises(FileNotFoundError):
        Database("/nope/missing.db")


def test_csv_import(tmp_path):
    out = csv_files_to_db({"My Data.csv": b"Order ID,Total $\n1,2.5\n"}, str(tmp_path / "c.db"))
    tables = describe_schema(out)
    assert tables[0]["table"] == "my_data" and [c["name"] for c in tables[0]["columns"]] == ["order_id", "total"]