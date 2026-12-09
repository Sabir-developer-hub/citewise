"""Evaluate the evaluator: how often does the judge agree with hand-labelled verdicts?

A case is one JSON line: an answer whose cited claims each have a known correct verdict.
  {"id": "...", "answer": "- claim [doc.md:4].\\n- claim [doc.md:9].",
   "labels": ["supported", "unsupported"], "note": "why"}

The most important number is the false-pass rate: claims the judge calls "supported"
that are not. Those are the errors that would let a bad answer through.
"""

from __future__ import annotations

import json
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

from citewise.evals.claims import extract_claims
from citewise.evals.judge import Judge

VERDICTS = ("supported", "partial", "unsupported")


@dataclass(frozen=True)
class CalibrationCase:
    id: str
    answer: str
    labels: list[str]
    note: str = ""


@dataclass
class CalibrationReport:
    rows: list[tuple[str, str, str, str]] = field(default_factory=list)  # case, claim, want, got
    errors: list[str] = field(default_factory=list)

    @property
    def n(self) -> int:
        return len(self.rows)

    @property
    def exact(self) -> float:
        return sum(w == g for _, _, w, g in self.rows) / max(1, self.n)

    @property
    def binary(self) -> float:
        """Agreement on 'fully supported' vs 'not', the decision that gates an answer."""
        hits = sum((w == "supported") == (g == "supported") for *_, w, g in self.rows)
        return hits / max(1, self.n)

    @property
    def false_pass(self) -> tuple[int, int]:
        bad = [g for *_, w, g in self.rows if w != "supported"]
        return sum(g == "supported" for g in bad), len(bad)

    def confusion(self) -> Counter:
        return Counter((w, g) for *_, w, g in self.rows)

    def table(self) -> str:
        fp, total_bad = self.false_pass
        conf = self.confusion()
        lines = [
            f"{self.n} labelled claims",
            "",
            "| metric | score |",
            "|---|---|",
            f"| Exact agreement (3 verdicts) | {self.exact:.0%} |",
            f"| Supported vs not | {self.binary:.0%} |",
            f"| False passes (bad claim judged supported) | {fp}/{total_bad} |",
            "",
            "| label \\ judge | " + " | ".join(VERDICTS) + " |",
            "|---|---|---|---|",
        ]
        for w in VERDICTS:
            lines.append(f"| {w} | " + " | ".join(str(conf[(w, g)]) for g in VERDICTS) + " |")
        wrong = [(c, cl, w, g) for c, cl, w, g in self.rows if w != g]
        if wrong:
            lines += ["", "Disagreements:"]
            lines += [f"- {c}: \"{cl}\" label {w}, judge {g}" for c, cl, w, g in wrong]
        if self.errors:
            lines += ["", "Errors:"] + [f"- {e}" for e in self.errors]
        return "\n".join(lines) + "\n"


def load_calibration(path: str | Path) -> list[CalibrationCase]:
    cases = []
    for n, line in enumerate(Path(path).read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        case = CalibrationCase(**json.loads(line))
        found = len(extract_claims(case.answer))
        if found != len(case.labels) or any(lb not in VERDICTS for lb in case.labels):
            raise ValueError(f"{path}:{n}: {found} claims but labels {case.labels}")
        cases.append(case)
    return cases


def calibrate(cases: list[CalibrationCase], judge: Judge, docs: str | Path,
              progress=lambda m: None) -> CalibrationReport:
    report = CalibrationReport()
    for case in cases:
        progress(f"judging {case.id}")
        j = judge.judge("(calibration: judge each claim against its cited passages)",
                        case.answer, [], docs)
        if j.error:
            report.errors.append(f"{case.id}: {j.error}")
            continue
        for claim, want in zip(j.claims, case.labels, strict=True):
            report.rows.append((case.id, claim.claim, want, claim.verdict))
    return report
