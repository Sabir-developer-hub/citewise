"""Retrieval evaluation: does search put the right passage near the top?

A test case is one JSON line: {"query": ..., "doc": "file.md", "must_contain": "exact phrase"}.
A hit counts as relevant if it comes from `doc` and its text contains `must_contain`, so
cases stay valid when chunking changes.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

from citewise.rag.index import Hit, Index


@dataclass(frozen=True)
class Case:
    query: str
    doc: str
    must_contain: str


@dataclass
class Report:
    label: str
    n: int
    recall: dict[int, float]  # k -> share of cases with a relevant hit in the top k
    mrr: float  # mean reciprocal rank of the first relevant hit (0 if none in top max_k)
    misses: list[Case]

    def row(self, ks: list[int]) -> str:
        cells = " | ".join(f"{self.recall[k]:.0%}" for k in ks)
        return f"| {self.label} | {cells} | {self.mrr:.3f} |"


def load_cases(path: str | Path) -> list[Case]:
    cases = []
    for n, line in enumerate(Path(path).read_text(encoding="utf-8").splitlines(), 1):
        if line.strip():
            try:
                cases.append(Case(**json.loads(line)))
            except (TypeError, json.JSONDecodeError) as e:
                raise ValueError(f"{path}:{n}: bad case: {e}") from e
    return cases


def is_relevant(hit: Hit, case: Case) -> bool:
    return hit.chunk.doc == case.doc and case.must_contain.lower() in hit.chunk.text.lower()


def evaluate(index: Index, cases: list[Case], label: str, ks: list[int], mode: str = "hybrid",
             weights: tuple[float, float] | None = None) -> Report:
    max_k = max(ks)
    found_at: list[int | None] = []
    misses = []
    for case in cases:
        hits = index.search(case.query, k=max_k, mode=mode, weights=weights)
        rank = next((r for r, h in enumerate(hits, 1) if is_relevant(h, case)), None)
        found_at.append(rank)
        if rank is None or rank > 1:
            misses.append(case)
    n = len(cases)
    recall = {k: sum(1 for r in found_at if r is not None and r <= k) / n for k in ks}
    mrr = sum(1 / r for r in found_at if r is not None) / n
    return Report(label, n, recall, mrr, misses)


def check_cases(index: Index, cases: list[Case]) -> list[str]:
    """Problems with the test set itself: phrases that no chunk of the doc contains."""
    problems = []
    for c in cases:
        if not any(ch.doc == c.doc and c.must_contain.lower() in ch.text.lower()
                   for ch in index.chunks):
            problems.append(f"no chunk of {c.doc} contains {c.must_contain!r} (query {c.query!r})")
    return problems
