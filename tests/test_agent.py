import pytest

from source.txt2sql.llm import LLMError


def test_retrieval_includes_fk_tables_and_examples(make_services):
    svc = make_services(schema_top_k=1)
    schemas, examples = svc.store.retrieve("order_items quantity unit_price", 1, 3)
    names = {s["table"] for s in schemas}
    assert "order_items" in names and {"orders", "products"} <= names  # top-1 hit + FK expansion
    assert len(examples) == 3


def test_self_correction_loop(make_services):
    svc = make_services([
        "```sql\nSELECT nme FROM customers\n```",           # SQLite error -> retry
        "```sql\nDROP TABLE orders\n```",                    # guard -> retry
        "```sql\nSELECT COUNT(*) AS n FROM customers;\n```",
        "There are 60 customers.",
    ])
    res = svc.agent.run("How many customers?")
    assert res.ok and res.rows == [(60,)] and res.answer == "There are 60 customers."
    assert [bool(a["error"]) for a in res.attempts] == [True, True, False]
    # the error text is fed back to the model
    assert "no such column" in svc.llm.calls[1][-1]["content"]


def test_gives_up_after_max_retries(make_services):
    svc = make_services(["SELECT x FROM nope"] * 3)
    res = svc.agent.run("anything")
    assert not res.ok and len(res.attempts) == 3 and "couldn't produce a working query" in res.answer


def test_blocked_column_is_enforced_by_engine(make_services):
    svc = make_services(
        ["SELECT email FROM customers", "SELECT name FROM customers LIMIT 1", "ok"],
        blocked_columns="customers.email",
    )
    res = svc.agent.run("list customer emails")
    assert res.ok and res.attempts[0]["error"] and res.columns == ["name"]


def test_broken_examples_are_dropped(make_services, tmp_path):
    bad = tmp_path / "ex.json"
    bad.write_text('[{"question":"good","sql":"SELECT 1"},{"question":"bad","sql":"SELECT nope FROM orders"}]')
    svc = make_services(examples_path=str(bad))
    _, examples = svc.store.retrieve("good", 3, 5)
    assert [e["question"] for e in examples] == ["good"]


def test_llm_error_propagates(make_services):
    svc = make_services([LLMError("down")])
    with pytest.raises(LLMError):
        svc.agent.run("hello there")
