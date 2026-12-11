"""End-to-end answer evaluation: run the agent on a question set, check and judge each answer.

A case is one JSON line:
  {"id": "leave-1", "question": "...", "facts": ["25 working days", ...]}
  {"id": "ceo", "question": "...", "answerable": false}   # the right answer is "not in sources"

Results are appended to results.jsonl as each case finishes, so an interrupted run
(free-tier quota, network) resumes where it stopped.
"""

from __future__ import annotations

import json
import time
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from pathlib import Path

from citewise.agent import Agent
from citewise.evals.claims import count_uncited_factual
from citewise.evals.judge import Judge
from citewise.verify import answer_with_verification


@dataclass(frozen=True)
class AnswerCase:
    id: str
    question: str
    facts: list[str] = field(default_factory=list)
    answerable: bool = True


@dataclass
class CaseResult:
    id: str
    question: str
    answerable: bool
    answer: str
    status: str
    facts: list[str]
    facts_present: list[bool]
    abstained: bool
    citations_total: int
    citations_verified: int
    repairs: int
    claims: list[dict]
    uncited_factual: int
    model_calls: int
    tool_calls: int
    input_tokens: int
    output_tokens: int
    cost_usd: float | None
    latency_s: float
    agent_model: str
    judge_model: str
    judge_error: str = ""
    error: str = ""
    tool_outputs: list[str] = field(default_factory=list)  # kept so answers can be re-judged

    @property
    def fact_recall(self) -> float | None:
        return sum(self.facts_present) / len(self.facts) if self.facts else None

    @property
    def abstention_correct(self) -> bool | None:
        """Unanswerable: must abstain and make no unsupported claims."""
        if self.answerable:
            return None
        return self.abstained and not any(c["verdict"] == "unsupported" for c in self.claims)


def load_answer_cases(path: str | Path) -> list[AnswerCase]:
    cases, ids = [], set()
    for n, line in enumerate(Path(path).read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        try:
            case = AnswerCase(**json.loads(line))
        except (TypeError, json.JSONDecodeError) as e:
            raise ValueError(f"{path}:{n}: bad case: {e}") from e
        if case.id in ids:
            raise ValueError(f"{path}:{n}: duplicate id {case.id!r}")
        ids.add(case.id)
        cases.append(case)
    return cases


def load_results(path: Path) -> dict[str, CaseResult]:
    if not path.is_file():
        return {}
    out = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            r = CaseResult(**json.loads(line))
            if not r.error:  # failed cases are retried on the next run
                out[r.id] = r
    return out


def run_case(case: AnswerCase, agent: Agent, judge: Judge, docs: str | None,
             repairs: int = 1) -> CaseResult:
    t0 = time.perf_counter()
    result, cites, rounds = answer_with_verification(agent, case.question, docs, repairs)
    j = judge.judge(case.question, result.answer, result.tool_outputs, docs, case.facts,
                    check_abstention=not case.answerable)
    return CaseResult(
        id=case.id, question=case.question, answerable=case.answerable,
        answer=result.answer, status=result.status,
        facts=case.facts, facts_present=j.facts_present, abstained=j.abstained,
        citations_total=len(cites.checks), citations_verified=cites.counts["ok"],
        repairs=rounds, claims=[asdict(c) for c in j.claims],
        uncited_factual=count_uncited_factual(result.answer),
        model_calls=len(result.steps), tool_calls=len(result.tool_calls),
        input_tokens=result.usage.input_tokens + result.usage.cache_read_tokens,
        output_tokens=result.usage.output_tokens, cost_usd=result.cost_usd,
        latency_s=round(time.perf_counter() - t0, 2),
        agent_model=", ".join(sorted({s.turn.model for s in result.steps})),
        judge_model=j.model, judge_error=j.error, tool_outputs=result.tool_outputs,
    )


def rejudge(results: list[CaseResult], cases: list[AnswerCase], judge: Judge,
            docs: str | None, progress: Callable[[str], None] = print) -> list[CaseResult]:
    """Score saved answers again with the current judge; the agent is not re-run."""
    by_id = {c.id: c for c in cases}
    for r in results:
        progress(f"re-judging {r.id}")
        case = by_id[r.id]
        j = judge.judge(case.question, r.answer, r.tool_outputs, docs, case.facts,
                        check_abstention=not case.answerable)
        r.facts, r.facts_present, r.abstained = case.facts, j.facts_present, j.abstained
        r.claims = [asdict(c) for c in j.claims]
        r.judge_model, r.judge_error = j.model, j.error
    return results


def run_eval(cases: list[AnswerCase], make_agent: Callable[[], Agent], judge: Judge,
             docs: str | None, out_dir: Path, repairs: int = 1, fresh: bool = False,
             progress: Callable[[str], None] = print,
             rejudge_saved: bool = False) -> list[CaseResult]:
    out_dir.mkdir(parents=True, exist_ok=True)
    results_path = out_dir / "results.jsonl"
    if fresh and results_path.exists():
        results_path.unlink()
    done = load_results(results_path)
    if rejudge_saved and done:
        rejudge([done[c.id] for c in cases if c.id in done], cases, judge, docs, progress)
        results_path.write_text("".join(json.dumps(asdict(r)) + "\n" for r in done.values()),
                                encoding="utf-8")
    for n, case in enumerate(cases, 1):
        if case.id in done:
            progress(f"[{n}/{len(cases)}] {case.id}: cached")
            continue
        progress(f"[{n}/{len(cases)}] {case.id}: running")
        try:
            r = run_case(case, make_agent(), judge, docs, repairs)
        except Exception as e:
            r = CaseResult(case.id, case.question, case.answerable, "", "error", case.facts,
                           [], False, 0, 0, 0, [], 0, 0, 0, 0, 0, None, 0.0, "", "",
                           error=f"{type(e).__name__}: {e}"[:500])
            progress(f"    error: {r.error[:160]}")
            if "RESOURCE_EXHAUSTED" in r.error or "quota" in r.error.lower():
                progress("    quota exhausted: stopping; re-run later to resume")
                with results_path.open("a", encoding="utf-8") as f:
                    f.write(json.dumps(asdict(r)) + "\n")
                break
        with results_path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(asdict(r)) + "\n")
        done[case.id] = r
    return [done[c.id] for c in cases if c.id in done]


def _pct(x: float | None) -> str:
    return "n/a" if x is None else f"{x:.0%}"


def scorecard(results: list[CaseResult], title: str = "Answer eval") -> str:
    answerable = [r for r in results if r.answerable]
    unanswerable = [r for r in results if not r.answerable]
    facts_total = sum(len(r.facts) for r in answerable)
    facts_hit = sum(sum(r.facts_present) for r in answerable)
    cites_total = sum(r.citations_total for r in results)
    cites_ok = sum(r.citations_verified for r in results)
    claims = [c for r in results for c in r.claims]
    verdicts = {v: sum(1 for c in claims if c["verdict"] == v)
                for v in ("supported", "partial", "unsupported")}
    abst_ok = sum(1 for r in unanswerable if r.abstention_correct)
    costs = [r.cost_usd for r in results if r.cost_usd is not None]
    lat = sorted(r.latency_s for r in results)
    lines = [
        f"# {title}",
        "",
        f"{len(results)} cases ({len(answerable)} answerable, {len(unanswerable)} unanswerable)"
        f" · agent: {', '.join(sorted({r.agent_model for r in results if r.agent_model}))}"
        f" · judge: {', '.join(sorted({r.judge_model for r in results if r.judge_model}))}",
        "",
        "| metric | score |",
        "|---|---|",
        f"| Fact recall (answerable) | {_pct(facts_hit / facts_total if facts_total else None)}"
        f" ({facts_hit}/{facts_total}) |",
        f"| Correct abstention (unanswerable) | "
        f"{_pct(abst_ok / len(unanswerable) if unanswerable else None)}"
        f" ({abst_ok}/{len(unanswerable)}) |",
        f"| Citations verified (deterministic) | "
        f"{_pct(cites_ok / cites_total if cites_total else None)} ({cites_ok}/{cites_total}) |",
        f"| Claims supported (judge) | "
        f"{_pct(verdicts['supported'] / len(claims) if claims else None)}"
        f" ({verdicts['supported']}/{len(claims)}) |",
        f"| Claims partial / unsupported | {verdicts['partial']} / {verdicts['unsupported']} |",
        f"| Uncited sentences with numbers | {sum(r.uncited_factual for r in results)} |",
        f"| Cases needing citation repair | {sum(1 for r in results if r.repairs)} |",
        f"| Latency p50 / max | {lat[len(lat) // 2]:.1f}s / {lat[-1]:.1f}s |" if lat else "",
        f"| Cost | {f'${sum(costs):.4f}' if costs else 'n/a (free tier)'} |",
        "",
        "## Per case",
        "",
        "| case | facts | citations | claims ok/partial/unsup | repairs | calls | time |",
        "|---|---|---|---|---|---|---|",
    ]
    for r in results:
        v = {k: sum(1 for c in r.claims if c["verdict"] == k)
             for k in ("supported", "partial", "unsupported")}
        facts = (f"{sum(r.facts_present)}/{len(r.facts)}" if r.answerable
                 else ("abstained ✓" if r.abstention_correct else "did not abstain ✗"))
        lines.append(f"| {r.id} | {facts} | {r.citations_verified}/{r.citations_total} | "
                     f"{v['supported']}/{v['partial']}/{v['unsupported']} | {r.repairs} | "
                     f"{r.model_calls} | {r.latency_s:.0f}s |")
    problems = [(r, c) for r in results for c in r.claims if c["verdict"] != "supported"]
    missed = [(r, f) for r in results for f, ok in zip(r.facts, r.facts_present, strict=False)
              if not ok]
    if problems or missed:
        lines += ["", "## Findings", ""]
    for r, c in problems:
        lines.append(f"- **{r.id}**, {c['verdict']}: \"{c['claim']}\" "
                     f"[{', '.join(c['cites'])}]: {c['reason']}")
    for r, f in missed:
        lines.append(f"- **{r.id}**, missing fact: {f}")
    return "\n".join(line for line in lines if line is not None) + "\n"


def run_summary(results: list[CaseResult]) -> dict:
    """Headline numbers for one eval run, for comparing models side by side."""
    from citewise.pricing import cost_usd
    from citewise.types import Usage

    answerable = [r for r in results if r.answerable]
    unanswerable = [r for r in results if not r.answerable]
    facts_total = sum(len(r.facts) for r in answerable)
    claims = [c for r in results for c in r.claims]
    lat = sorted(r.latency_s for r in results)
    costs, estimated = [], False
    for r in results:
        if r.cost_usd is not None:
            costs.append(r.cost_usd)
        else:  # older runs: estimate from saved token counts (cache split unknown)
            c = cost_usd(r.agent_model, Usage(r.input_tokens, r.output_tokens))
            if c is not None:
                costs.append(c)
                estimated = True
    return {
        "model": ", ".join(sorted({r.agent_model for r in results if r.agent_model})),
        "judge": ", ".join(sorted({r.judge_model for r in results if r.judge_model})),
        "cases": len(results),
        "fact_recall": sum(sum(r.facts_present) for r in answerable) / facts_total
        if facts_total else None,
        "abstention": sum(1 for r in unanswerable if r.abstention_correct) / len(unanswerable)
        if unanswerable else None,
        "citations_ok": sum(r.citations_verified for r in results)
        / max(1, sum(r.citations_total for r in results)),
        "supported": sum(c["verdict"] == "supported" for c in claims) / len(claims)
        if claims else None,
        "repairs": sum(1 for r in results if r.repairs),
        "calls": sum(r.model_calls for r in results) / max(1, len(results)),
        "latency_p50": lat[len(lat) // 2] if lat else None,
        "cost_per_q": sum(costs) / len(costs) if len(costs) == len(results) and costs else None,
        "cost_estimated": estimated,
        "tokens_per_q": sum(r.input_tokens + r.output_tokens for r in results)
        / max(1, len(results)),
    }


def compare_table(runs: dict[str, list[CaseResult]]) -> str:
    """Markdown table comparing several eval runs (e.g. one per model)."""
    lines = [
        "| run | agent model | fact recall | abstention | citations ok | claims supported "
        "| repairs | calls/q | tokens/q | p50 latency | cost/q |",
        "|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for name, results in runs.items():
        s = run_summary(results)
        cost = ("n/a" if s["cost_per_q"] is None
                else ("~" if s["cost_estimated"] else "") + f"${s['cost_per_q']:.5f}")
        latency = "n/a" if s["latency_p50"] is None else f"{s['latency_p50']:.0f}s"
        lines.append(
            f"| {name} | {s['model']} | {_pct(s['fact_recall'])} | {_pct(s['abstention'])} | "
            f"{_pct(s['citations_ok'])} | {_pct(s['supported'])} | {s['repairs']}/{s['cases']} "
            f"| {s['calls']:.1f} | {s['tokens_per_q']:,.0f} | {latency} | {cost} |")
    return "\n".join(lines) + "\n"
