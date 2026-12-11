"""Benchmark citewise configurations end to end on the handbook answer set.

Every configuration answers the same 12 questions and is scored by the same judge
(gemini-3.5-flash-lite), so differences come from the configuration, not the grader.
Runs are resumable: re-run after a free-tier quota stop and only missing cases execute.

    python scripts/benchmark.py            # run everything missing, then write the table
    python scripts/benchmark.py --table    # only rebuild the table from saved runs
"""

from __future__ import annotations

import shutil
import sys
from pathlib import Path

from citewise import cli
from citewise.evals.answers import compare_table, load_results

ROOT = Path(__file__).resolve().parents[1]
HANDBOOK = ROOT / "examples" / "handbook"
RUNS = ROOT / "evals" / "runs"
CASES = ROOT / "evals" / "answers_handbook.jsonl"
JUDGE = "gemini-3.5-flash-lite"
KEYWORD_DOCS = ROOT / ".bench" / "handbook-keyword"  # same files, keyword-only index

# name -> (extra eval-answers arguments, docs folder, what it measures)
CONFIGS: dict[str, tuple[list[str], Path, str]] = {
    "gemini-3.1-flash-lite": ([], HANDBOOK, "baseline: vector search, 1 repair round"),
    "gemini-3.5-flash-lite": (["--model", "gemini-3.5-flash-lite"], HANDBOOK,
                              "a newer, pricier model"),
    "3.1-flash-lite-keyword-search": ([], KEYWORD_DOCS,
                                      "BM25 keyword search instead of embeddings"),
    "3.1-flash-lite-no-repair": (["--repairs", "0"], HANDBOOK,
                                 "citation repair turned off"),
}


def prepare_keyword_docs() -> None:
    """A copy of the handbook indexed without embeddings, so search is BM25 only."""
    if (KEYWORD_DOCS / ".citewise").exists():
        return
    shutil.rmtree(KEYWORD_DOCS, ignore_errors=True)
    shutil.copytree(HANDBOOK, KEYWORD_DOCS, ignore=shutil.ignore_patterns(".citewise"))
    assert cli.main(["index", str(KEYWORD_DOCS), "--embedder", "none"]) == 0


def run(name: str) -> int:
    extra, docs, _ = CONFIGS[name]
    return cli.main(["eval-answers", "--cases", str(CASES), "--docs", str(docs), "--no-web",
                     "--provider", "gemini", "--judge-model", JUDGE,
                     "--out", str(RUNS / name), *extra])


def table() -> str:
    runs = {n: list(load_results(RUNS / n / "results.jsonl").values()) for n in CONFIGS}
    runs = {n: r for n, r in runs.items() if r}
    total = sum(1 for line in CASES.read_text(encoding="utf-8").splitlines() if line.strip())
    lines = ["| run | what changes | questions answered |", "|---|---|---|"]
    lines += [f"| {n} | {CONFIGS[n][2]} | {len(r)}/{total} |" for n, r in runs.items()]
    return "\n".join(lines) + "\n\n" + compare_table(runs)


def main() -> int:
    if "--table" not in sys.argv:
        prepare_keyword_docs()
        for name in CONFIGS:
            print(f"\n=== {name} ===", file=sys.stderr)
            if run(name) not in (0, 3):
                print(f"{name}: not finished (quota?); re-run later to resume",
                      file=sys.stderr)
    out = table()
    (RUNS / "BENCHMARKS.md").write_text("# Benchmarks\n\n" + out, encoding="utf-8")
    print(out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
