import json
from pathlib import Path

from source.txt2sql.db import Database
from source.txt2sql.seed import seed


def test_golden_sql_is_valid_and_non_empty(tmp_path):
    seed(str(tmp_path / "g.db"))
    db = Database(str(tmp_path / "g.db"))
    cases = json.loads((Path(__file__).parent.parent / "evals" / "golden.json").read_text())
    assert len(cases) >= 10
    for case in cases:
        assert db.execute(case["sql"]).rows, case["q"]
