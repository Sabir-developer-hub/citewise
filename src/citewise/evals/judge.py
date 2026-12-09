"""LLM judge: are the cited passages really backing each claim, and are the key facts there?

One judge call per answer covers both checks, to keep cost (and free-tier quota) low.
The judge runs through the same Provider interface as the agent, with no tools.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

from citewise.evals.claims import Claim, extract_claims, gather_passages
from citewise.providers.base import Provider
from citewise.types import Usage

Verdict = Literal["supported", "partial", "unsupported"]

JUDGE_SYSTEM = """\
You are a strict fact-checking judge for a research assistant's answers.
You get the question, each cited claim followed by the exact passages that claim cites, \
and optionally a list of reference facts. Judge each claim ONLY against the passages \
listed under it: text shown under another claim does not count, even if it would \
support this one. Never use outside knowledge.

Verdicts for each claim:
- "supported": every part of the claim is stated or directly implied by its own passages.
- "partial": the core is in its passages, but the claim adds or overstates something: \
a planned action described as done, a detail or cause not in the source, a scope \
broader than the source, or a dropped condition.
- "unsupported": its passages do not contain the claim (e.g. they are about something \
else) or contradict it (e.g. a different number, date or rule).

Reply with JSON only, no prose and no code fences, exactly in this shape:
{"claims": [{"id": 1, "verdict": "supported", "reason": "short reason"}],
 "facts": [{"id": 1, "present": true}],
 "abstained": false}
"abstained" is true if the answer says that some or all of the requested information \
is not available in the sources."""


@dataclass
class ClaimVerdict:
    id: int
    claim: str
    cites: list[str]
    verdict: Verdict
    reason: str


@dataclass
class Judgement:
    claims: list[ClaimVerdict] = field(default_factory=list)
    facts_present: list[bool] = field(default_factory=list)
    abstained: bool = False
    usage: Usage = field(default_factory=Usage)
    model: str = ""
    error: str = ""

    @property
    def counts(self) -> dict[str, int]:
        out = {"supported": 0, "partial": 0, "unsupported": 0}
        for c in self.claims:
            out[c.verdict] += 1
        return out

    def summary(self) -> str:
        if self.error:
            return f"claim support: judge failed ({self.error})"
        if not self.claims:
            return "claim support: no cited claims"
        c = self.counts
        return (f"claim support: {c['supported']}/{len(self.claims)} supported, "
                f"{c['partial']} partial, {c['unsupported']} unsupported")


def _prompt(question: str, claims: list[Claim], passages, claim_sources,
            facts: list[str]) -> str:
    # Each claim is shown with only its own passages, so the judge cannot borrow
    # support from a passage another claim cited (a failure seen in a live run).
    by_id = {p.id: p for p in passages}
    parts = [f"QUESTION:\n{question}", "CLAIMS, EACH WITH ONLY THE PASSAGES IT CITES:"]
    for c in claims:
        block = [f"CLAIM {c.id}: {c.text}"]
        for sid in claim_sources[c.id]:
            p = by_id[sid]
            block.append(f"  passage [{p.cite}]:\n" + "\n".join(
                f"    {line}" for line in p.text.splitlines()))
        parts.append("\n".join(block))
    if facts:
        parts.append("REFERENCE FACTS (is each one stated in the answer below?):")
        parts += [f"{i}. {f}" for i, f in enumerate(facts, 1)]
    return "\n\n".join(parts)


def _parse_json(text: str) -> dict:
    text = text.strip()
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text)
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end <= start:
        raise ValueError("no JSON object in judge reply")
    return json.loads(text[start : end + 1])


class Judge:
    def __init__(self, provider: Provider) -> None:
        self.provider = provider

    def judge(self, question: str, answer: str, tool_outputs: list[str],
              library_root: str | Path | None = None, facts: list[str] | None = None,
              check_abstention: bool = False) -> Judgement:
        """Judge claim support; with facts or check_abstention, also read the full answer."""
        facts = facts or []
        claims = extract_claims(answer)
        if not claims and not facts and not check_abstention:
            return Judgement()
        passages, claim_sources = gather_passages(claims, tool_outputs, library_root)
        prompt = _prompt(question, claims, passages, claim_sources, facts)
        if facts or check_abstention:
            prompt += f"\n\nFULL ANSWER (for the reference facts and abstention):\n{answer}"

        convo = self.provider.start(JUDGE_SYSTEM, [])
        usage, model, data, error = Usage(), "", None, ""
        message = prompt
        for _attempt in range(2):
            turn = convo.send(user_text=message)
            usage, model = usage + turn.usage, turn.model
            try:
                data = _parse_json(turn.text)
                break
            except (ValueError, json.JSONDecodeError) as e:
                error = f"bad JSON: {e}"
                message = "Your reply was not valid JSON. Reply again with only the JSON object."
        if data is None:
            return Judgement(usage=usage, model=model, error=error)

        by_id = {int(c.get("id", -1)): c for c in data.get("claims", []) if isinstance(c, dict)}
        verdicts = []
        for c in claims:
            j = by_id.get(c.id, {})
            v = j.get("verdict") if j.get("verdict") in ("supported", "partial",
                                                         "unsupported") else "unsupported"
            reason = j.get("reason", "") if j else "judge returned no verdict"
            verdicts.append(ClaimVerdict(c.id, c.text, [x.raw for x in c.citations], v, reason))
        fact_map = {int(f.get("id", -1)): bool(f.get("present"))
                    for f in data.get("facts", []) if isinstance(f, dict)}
        return Judgement(
            claims=verdicts,
            facts_present=[fact_map.get(i, False) for i in range(1, len(facts) + 1)],
            abstained=bool(data.get("abstained", False)),
            usage=usage,
            model=model,
        )
