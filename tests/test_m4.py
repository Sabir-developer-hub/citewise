"""Milestone 4: claim extraction, the LLM judge, answer evals and the scorecard."""

import json

import pytest

from citewise.agent import Agent
from citewise.evals.answers import AnswerCase, load_answer_cases, run_eval, scorecard
from citewise.evals.claims import count_uncited_factual, extract_claims, gather_passages
from citewise.evals.judge import Judge, _parse_json
from citewise.providers.fake import FakeProvider, turn
from citewise.tools import DocumentLibrary, ToolRegistry
from citewise.types import ToolCall

POSTMORTEM = """# Postmortem

## Action items
1. Lint migrations in CI (owner: platform team).
2. Make health checks run a real query.
"""


@pytest.fixture
def lib(tmp_path):
    (tmp_path / "pm.md").write_text(POSTMORTEM, encoding="utf-8")
    return tmp_path


def _judge_reply(claims, facts=(), abstained=False):
    return json.dumps({"claims": [{"id": i, "verdict": v, "reason": r}
                                  for i, (v, r) in enumerate(claims, 1)],
                       "facts": [{"id": i, "present": p} for i, p in enumerate(facts, 1)],
                       "abstained": abstained})


# ---------- claims ----------

def test_extract_claims_from_markdown():
    answer = ("# Title\n\n* **Linting** is in CI [pm.md:4]. Health checks were fixed "
              "[pm.md:5].\n1. Uncited sentence.\n| --- | --- |\nSee [a](https://x.org).")
    claims = extract_claims(answer)
    assert [c.text for c in claims] == ["Linting is in CI.", "Health checks were fixed."]
    assert [c.citations[0].raw for c in claims] == ["pm.md:4", "pm.md:5"]


def test_count_uncited_factual():
    assert count_uncited_factual("Revenue grew 38% last year to a record.\nCited 5 [a.md:1].") == 1


def test_gather_passages_dedupes_and_reads_lines(lib):
    claims = extract_claims("A [pm.md:4]. B [pm.md:4]. C [pm.md:5]. D [pm.md:99].")
    passages, sources = gather_passages(claims, [], lib)
    assert [p.cite for p in passages] == ["pm.md:4", "pm.md:5", "pm.md:99"]
    assert passages[0].text == ("(in section: Action items)\n"
                                "1. Lint migrations in CI (owner: platform team).")
    assert passages[2].text == "(source text unavailable)"
    assert sources == {1: ["S1"], 2: ["S1"], 3: ["S2"], 4: ["S3"]}


def test_web_passage_picks_relevant_paragraphs():
    page = ("[https://ex.org/p]\n" + "Unrelated paragraph about cooking pasta at home.\n\n" * 3
            + "RAG was introduced in a 2020 paper by Lewis and colleagues.\n\n")
    claims = extract_claims("RAG was introduced in 2020 [https://ex.org/p].")
    passages, _ = gather_passages(claims, [page], None)
    assert passages[0].text.startswith("RAG was introduced") or "2020 paper" in passages[0].text


# ---------- judge ----------

def test_parse_json_tolerates_fences():
    assert _parse_json('```json\n{"claims": []}\n```') == {"claims": []}
    with pytest.raises(ValueError):
        _parse_json("no json here")


def test_judge_flags_overstated_claim(lib):
    reply = _judge_reply([("supported", "listed"), ("partial", "planned, not done")])
    provider = FakeProvider([turn(reply)])
    j = Judge(provider).judge("done?", "Linting is in CI [pm.md:4]. Health checks were "
                              "fixed [pm.md:5].", [], lib)
    assert [c.verdict for c in j.claims] == ["supported", "partial"]
    assert j.summary() == "claim support: 1/2 supported, 1 partial, 0 unsupported"
    prompt = provider.received[0]["user_text"]
    assert ("CLAIM 2: Health checks were fixed.\n  passage [pm.md:5]:\n"
            "    (in section: Action items)\n"
            "    2. Make health checks run a real query.") in prompt
    # claim 1's passage is not shown under claim 2
    assert "Lint migrations" not in prompt.split("CLAIM 2:")[1]


def test_judge_retries_bad_json_then_gives_up(lib):
    ok = Judge(FakeProvider([turn("sorry"), turn(_judge_reply([("supported", "")]))]))
    assert ok.judge("q", "X [pm.md:4].", [], lib).claims[0].verdict == "supported"
    bad = Judge(FakeProvider([turn("nope"), turn("still nope")]))
    j = bad.judge("q", "X [pm.md:4].", [], lib)
    assert j.error and "judge failed" in j.summary()


def test_judge_missing_verdict_counts_as_unsupported(lib):
    j = Judge(FakeProvider([turn('{"claims": [], "facts": [{"id": 1, "present": true}]}')]))
    res = j.judge("q", "X [pm.md:4].", [], lib, facts=["x", "y"])
    assert res.claims[0].verdict == "unsupported"
    assert res.facts_present == [True, False]


def test_judge_skips_call_when_nothing_to_judge():
    provider = FakeProvider([])
    assert Judge(provider).judge("q", "No citations here.", []).claims == []
    assert provider.received == []


# ---------- answer eval runner ----------

def _cases(tmp_path):
    p = tmp_path / "cases.jsonl"
    p.write_text(
        '{"id": "lint", "question": "Is linting done?", "facts": ["linting in CI", "x"]}\n'
        '{"id": "ceo", "question": "Who is the CEO?", "answerable": false}\n',
        encoding="utf-8")
    return load_answer_cases(p)


def test_load_cases_rejects_duplicates(tmp_path):
    p = tmp_path / "c.jsonl"
    p.write_text('{"id": "a", "question": "q"}\n{"id": "a", "question": "q"}\n',
                 encoding="utf-8")
    with pytest.raises(ValueError, match="duplicate"):
        load_answer_cases(p)


def test_run_eval_scores_and_resumes(tmp_path, lib):
    cases = _cases(tmp_path)
    reg = ToolRegistry(DocumentLibrary(lib).tools())
    agent_turns = [
        turn(tool_calls=[ToolCall("r", "read_document", {"path": "pm.md"})]),
        turn("Linting is in CI [pm.md:4]."),
        turn("The sources do not name the CEO."),
    ]
    agent_provider = FakeProvider(agent_turns)
    judge = Judge(FakeProvider([
        turn(_judge_reply([("supported", "ok")], facts=[True, False])),
        turn(_judge_reply([], abstained=True)),
    ]))
    out = tmp_path / "out"
    results = run_eval(cases, lambda: Agent(agent_provider, reg), judge, str(lib), out,
                       progress=lambda m: None)
    lint, ceo = results
    assert lint.fact_recall == 0.5 and lint.citations_verified == 1 and lint.repairs == 0
    assert ceo.abstention_correct is True

    card = scorecard(results)
    assert "| Fact recall (answerable) | 50% (1/2) |" in card
    assert "| Correct abstention (unanswerable) | 100% (1/1) |" in card
    assert "| Claims supported (judge) | 100% (1/1) |" in card
    assert "- **lint**, missing fact: x" in card

    # second run: everything comes from results.jsonl, no model calls
    def boom():
        raise AssertionError("should not run the agent again")

    again = run_eval(cases, boom, Judge(FakeProvider([])), str(lib), out,
                     progress=lambda m: None)
    assert [r.id for r in again] == ["lint", "ceo"]


def test_run_eval_stops_on_quota_and_retries_errors(tmp_path, lib):
    cases = [AnswerCase("a", "q"), AnswerCase("b", "q")]

    def quota_agent():
        raise RuntimeError("429 RESOURCE_EXHAUSTED")

    msgs = []
    out = tmp_path / "o"
    results = run_eval(cases, quota_agent, Judge(FakeProvider([])), None, out,
                       progress=msgs.append)
    assert results == []  # errors are not counted as results
    assert any("quota exhausted" in m for m in msgs)
    assert "[2/2]" not in " ".join(msgs)  # stopped after the first case
    assert len((out / "results.jsonl").read_text().splitlines()) == 1


# ---------- CLI ----------

def test_cli_eval_answers_end_to_end(tmp_path, lib, monkeypatch, capsys):
    from citewise import cli

    cases = tmp_path / "cases.jsonl"
    cases.write_text('{"id": "lint", "question": "Is linting done?", "facts": ["linting"]}\n',
                     encoding="utf-8")
    agent_p = FakeProvider([
        turn(tool_calls=[ToolCall("r", "read_document", {"path": "pm.md"})]),
        turn("Linting is in CI [pm.md:4]."),
    ])
    judge_p = FakeProvider([turn(_judge_reply([("partial", "owner only")], facts=[True]))])
    made = []

    def fake_get_provider(name, **kw):
        made.append(kw.get("model"))
        return judge_p if len(made) == 1 else agent_p  # judge is built first

    monkeypatch.setattr(cli, "get_provider", fake_get_provider)
    out = tmp_path / "res"
    code = cli.main(["eval-answers", "--cases", str(cases), "--docs", str(lib), "--no-web",
                     "--provider", "gemini", "--out", str(out), "--min-supported", "0.9"])
    assert code == 3  # 0% supported < 90%
    assert made[0] == "gemini-3.5-flash-lite"  # judge uses a different model by default
    assert "partial" in (out / "scorecard.md").read_text(encoding="utf-8")
    assert "FAIL: supported claims 0% < 90%" in capsys.readouterr().err


def test_rejudge_rescores_saved_answers_without_the_agent(tmp_path, lib):
    cases = [AnswerCase("lint", "Is linting done?", ["linting"])]
    reg = ToolRegistry(DocumentLibrary(lib).tools())
    first = Judge(FakeProvider([turn(_judge_reply([("supported", "")], facts=[True]))]))
    agent_p = FakeProvider([turn("Linting is in CI [pm.md:4].")])
    out = tmp_path / "o"
    run_eval(cases, lambda: Agent(agent_p, reg), first, str(lib), out, repairs=0,
             progress=lambda m: None)

    def no_agent():
        raise AssertionError("agent must not run")

    stricter = Judge(FakeProvider([turn(_judge_reply([("partial", "owner")], facts=[True]))]))
    [r] = run_eval(cases, no_agent, stricter, str(lib), out, progress=lambda m: None,
                   rejudge_saved=True)
    assert r.claims[0]["verdict"] == "partial"
    reloaded = run_eval(cases, no_agent, Judge(FakeProvider([])), str(lib), out,
                        progress=lambda m: None)
    assert reloaded[0].claims[0]["verdict"] == "partial"  # saved to disk
