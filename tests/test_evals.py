import json

from citewise.evals import Case, check_cases, evaluate, load_cases
from citewise.rag import HashEmbedder, Index


def test_retrieval_eval_metrics(tmp_path):
    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "a.md").write_text("# A\n\nCats purr loudly.\n\n## B\n\nDogs bark at night.\n")
    index, _ = Index.build(docs, HashEmbedder(64))

    cases_file = tmp_path / "cases.jsonl"
    rows = [
        {"query": "dogs bark", "doc": "a.md", "must_contain": "Dogs bark"},
        {"query": "cats purr", "doc": "a.md", "must_contain": "Cats purr"},
        {"query": "zebra", "doc": "a.md", "must_contain": "Dogs bark"},  # unfindable by words
    ]
    cases_file.write_text("\n".join(json.dumps(r) for r in rows))
    cases = load_cases(cases_file)
    assert check_cases(index, cases) == []

    r = evaluate(index, cases, "kw", ks=[1, 5], mode="keyword")
    assert r.recall[1] == 2 / 3 and r.recall[5] == 2 / 3
    assert abs(r.mrr - 2 / 3) < 1e-9
    assert [c.query for c in r.misses] == ["zebra"]
    assert r.row([1, 5]) == "| kw | 67% | 67% | 0.667 |"


def test_check_cases_flags_impossible_cases(tmp_path):
    (tmp_path / "a.md").write_text("hello\n")
    index, _ = Index.build(tmp_path, None)
    problems = check_cases(index, [Case("q", "a.md", "not there"), Case("q", "b.md", "hello")])
    assert len(problems) == 2
