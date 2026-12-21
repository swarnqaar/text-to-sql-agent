import pytest

from source.txt2sql.safety import UnsafeSQLError, extract_sql, validate_sql


@pytest.mark.parametrize("sql", [
    "DELETE FROM orders", "SELECT 1; DROP TABLE orders", "PRAGMA table_info(orders)",
    "INSERT INTO t VALUES (1)", "UPDATE orders SET status='x'", "ATTACH DATABASE 'x.db' AS x",
    "CREATE TABLE t (a)", "REPLACE INTO t VALUES (1)", "SELECT * FROM t /* x */ ; DROP TABLE t",
    "", "   ;  ", "EXPLAIN SELECT 1", "WITH a AS (SELECT 1) DELETE FROM t",
])
def test_blocks_unsafe(sql):
    with pytest.raises(UnsafeSQLError):
        validate_sql(sql)


@pytest.mark.parametrize("sql", [
    "SELECT * FROM orders;", "select 'drop table x' as s", "SELECT replace(name,'a','b') FROM products",
    "WITH a AS (SELECT 1 AS x) SELECT * FROM a -- UPDATE everything", "SELECT created_at FROM t",
    'SELECT "update" FROM t', "SELECT 1 /* DELETE */",
])
def test_allows_safe(sql):
    assert validate_sql(sql)


def test_trailing_semicolon_removed():
    assert validate_sql("SELECT 1;") == "SELECT 1"


def test_extract_sql_variants():
    assert extract_sql("```sql\nSELECT 1\n```") == "SELECT 1"
    assert extract_sql("<think>hmm</think>\nSELECT 2") == "SELECT 2"
    assert extract_sql("```\nSELECT 3\n```") == "SELECT 3"