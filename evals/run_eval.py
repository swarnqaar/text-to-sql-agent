"""Execution-accuracy evaluation against a golden set (needs a real GROQ_API_KEY).

Usage: python evals/run_eval.py [--min-accuracy 0.8]
A question passes when the agent's result set equals the gold result set (column names and row order ignored).
"""
from __future__ import annotations

import argparse
import json
import sys
import tempfile
from pathlib import Path

from source.txt2sql.config import get_settings
from source.txt2sql.seed import seed
from source.txt2sql.services import build_services


def normalise(rows) -> list:
    def cell(v):
        return round(v, 2) if isinstance(v, float) else v
    return sorted((tuple(cell(v) for v in r) for r in rows), key=repr)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--min-accuracy", type=float, default=0.8)
    args = ap.parse_args()

    golden = json.loads((Path(__file__).parent / "golden.json").read_text())
    tmp = tempfile.mkdtemp()
    settings = get_settings().model_copy(update={
        "db_path": f"{tmp}/eval.db", "qdrant_path": f"{tmp}/qdrant", "qdrant_url": "", "audit_log_path": "",
        "allowed_tables": "", "blocked_columns": "", "examples_path": "",
    })
    seed(settings.db_path)
    problems = settings.runtime_problems()
    if problems:
        sys.exit("Config error: " + "; ".join(problems))
    svc = build_services(settings)
    passed = 0
    try:
        for case in golden:
            gold = normalise(svc.db.execute(case["sql"]).rows)
            res = svc.agent.run(case["q"])
            ok = res.ok and normalise(res.rows) == gold
            passed += ok
            print(f"{'PASS' if ok else 'FAIL'}  {case['q']}  (attempts={len(res.attempts)})")
            if not ok:
                print(f"      got : {res.sql or res.error}")
    finally:
        svc.close()
    acc = passed / len(golden)
    print(f"\nExecution accuracy: {passed}/{len(golden)} = {acc:.0%}")
    sys.exit(0 if acc >= args.min_accuracy else 1)


if __name__ == "__main__":
    main()
