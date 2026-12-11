"""Milestone 5: OpenAI-compatible provider (OpenAI, Ollama, ...) and the price table."""

import json

import pytest

pytest.importorskip("openai")
from openai.types.chat import ChatCompletion  # noqa: E402

from citewise.agent import Agent  # noqa: E402
from citewise.pricing import cost_usd, find_price  # noqa: E402
from citewise.providers import get_provider  # noqa: E402
from citewise.providers.openai_compat import OpenAICompatProvider  # noqa: E402
from citewise.tools import ToolRegistry  # noqa: E402
from citewise.types import ToolResult, Usage  # noqa: E402


def completion(content=None, tool_calls=(), finish="stop", model="gpt-5.4-mini",
               prompt=100, out=20, cached=0, refusal=None):
    msg = {"role": "assistant", "content": content, "refusal": refusal}
    if tool_calls:
        msg["tool_calls"] = [
            {"id": cid, "type": "function", "function": {"name": name, "arguments": args}}
            for cid, name, args in tool_calls
        ]
    return ChatCompletion.model_validate({
        "id": "r", "object": "chat.completion", "created": 0, "model": model,
        "choices": [{"index": 0, "finish_reason": finish, "message": msg}],
        "usage": {"prompt_tokens": prompt, "completion_tokens": out,
                  "total_tokens": prompt + out,
                  "prompt_tokens_details": {"cached_tokens": cached}},
    })


class FakeClient:
    """Stands in for openai.OpenAI: records requests, replays responses."""

    def __init__(self, responses):
        self.responses = list(responses)
        self.requests = []
        self.chat = self
        self.completions = self

    def create(self, **req):
        self.requests.append(json.loads(json.dumps(req)))  # snapshot, like a real HTTP call
        return self.responses.pop(0)


def lookup(city: str) -> str:
    """Look up a city.

    Args:
        city: City name.
    """
    return f"{city}: sunny"


def test_tool_call_round_trip_keeps_ids_and_order():
    client = FakeClient([
        completion(tool_calls=[("c1", "lookup", '{"city": "Lahore"}'),
                               ("c2", "lookup", '{"city": "Oslo"}')], finish="tool_calls"),
        completion("Lahore is sunny [x].", prompt=150, cached=100),
    ])
    p = OpenAICompatProvider("openai", client=client, effort="low")
    convo = p.start("be brief", ToolRegistry([lookup]).specs)
    t1 = convo.send(user_text="weather?")
    assert t1.stop == "tool_calls" and [c.arguments["city"] for c in t1.tool_calls] == [
        "Lahore", "Oslo"]
    t2 = convo.send(tool_results=[ToolResult("c1", "Lahore: sunny"),
                                  ToolResult("c2", "boom", is_error=True)])
    assert t2.stop == "done" and t2.text == "Lahore is sunny [x]."
    assert t2.usage == Usage(input_tokens=50, output_tokens=20, cache_read_tokens=100)

    first, second = client.requests
    assert first["messages"][0] == {"role": "system", "content": "be brief"}
    assert first["tools"][0]["function"]["name"] == "lookup"
    assert first["max_completion_tokens"] == 16000 and first["reasoning_effort"] == "low"
    roles = [m["role"] for m in second["messages"]]
    assert roles == ["system", "user", "assistant", "tool", "tool"]
    assert [tc["id"] for tc in second["messages"][2]["tool_calls"]] == ["c1", "c2"]
    assert second["messages"][4] == {"role": "tool", "tool_call_id": "c2",
                                     "content": "ERROR: boom"}


def test_ollama_preset_request_and_free_cost():
    client = FakeClient([completion("hi", model="qwen3:4b")])
    p = get_provider("ollama", client=client, effort="high")
    t = p.start("s", []).send(user_text="q")
    req = client.requests[0]
    assert "max_tokens" in req and "max_completion_tokens" not in req
    assert "reasoning_effort" not in req and "tools" not in req
    assert t.model == "ollama/qwen3:4b" and cost_usd(t.model, t.usage) == 0.0


def test_reasoning_effort_only_for_reasoning_models():
    client = FakeClient([completion("x", model="gpt-4.1-mini")])
    OpenAICompatProvider("openai", model="gpt-4.1-mini", effort="high",
                         client=client).start("s", []).send(user_text="q")
    assert "reasoning_effort" not in client.requests[0]


@pytest.mark.parametrize(("kwargs", "stop"), [
    ({"finish": "length", "content": "cut"}, "max_tokens"),
    ({"finish": "content_filter"}, "refusal"),
    ({"refusal": "I can't help with that."}, "refusal"),
])
def test_stop_reasons(kwargs, stop):
    t = OpenAICompatProvider("openai", client=FakeClient([completion(**kwargs)])).start(
        "s", []).send(user_text="q")
    assert t.stop == stop
    if stop == "refusal":
        assert t.refusal_detail


def test_broken_tool_json_becomes_a_recoverable_tool_error():
    client = FakeClient([
        completion(tool_calls=[("c1", "lookup", '{"city": "Lah')], finish="tool_calls"),
        completion(tool_calls=[("c2", "lookup", '{"city": "Lahore"}')], finish="tool_calls"),
        completion("Lahore: sunny."),
    ])
    result = Agent(OpenAICompatProvider("openai", client=client),
                   ToolRegistry([lookup])).run("weather?")
    assert result.status == "done" and result.answer == "Lahore: sunny."
    first_result = client.requests[1]["messages"][-1]
    assert first_result["role"] == "tool" and first_result["content"].startswith("ERROR")
    assert client.requests[2]["messages"][-1]["content"] == "Lahore: sunny"


def test_price_lookup_prefix_and_override(tmp_path, monkeypatch):
    assert find_price("gemini-3.1-flash-lite-001") == find_price("gemini-3.1-flash-lite")
    assert find_price("gemini-3.5-flash-lite").input == 0.30  # longest prefix wins
    assert find_price("gemini-3.5-flash").input == 1.50
    assert find_price("unknown-model") is None
    u = Usage(input_tokens=1_000_000, output_tokens=1_000_000, cache_read_tokens=1_000_000)
    assert cost_usd("gemini-3.1-flash-lite", u) == pytest.approx(0.25 + 1.50 + 0.025)

    prices = tmp_path / "prices.json"
    prices.write_text('{"my-model": {"input": 1, "output": 2}}', encoding="utf-8")
    monkeypatch.setenv("CITEWISE_PRICES", str(prices))
    assert cost_usd("my-model", Usage(1_000_000, 0)) == pytest.approx(1.0)


def test_unknown_provider_lists_choices():
    with pytest.raises(ValueError, match="ollama"):
        get_provider("nope")


def test_compare_runs_table(tmp_path, capsys):
    from citewise import cli
    from citewise.evals.answers import CaseResult

    def result(cid, model, cost, verdicts, present):
        return CaseResult(cid, "q", True, "a", "done", ["f1", "f2"], present, False, 2, 2, 0,
                          [{"verdict": v} for v in verdicts], 0, 3, 2, 1000, 200, cost, 10.0,
                          model, "judge")

    for name, model, cost in [("gem", "gemini-3.1-flash-lite", None), ("local", "ollama/q", 0.0)]:
        d = tmp_path / name
        d.mkdir()
        rows = [result("a", model, cost, ["supported", "partial"], [True, True]),
                result("b", model, cost, ["supported", "supported"], [True, False])]
        (d / "results.jsonl").write_text(
            "".join(json.dumps(r.__dict__) + "\n" for r in rows), encoding="utf-8")
    assert cli.main(["compare-runs", str(tmp_path / "gem"), str(tmp_path / "local")]) == 0
    out = capsys.readouterr().out
    assert "| gem | gemini-3.1-flash-lite | 75% |" in out and "| 75% | 0/2 |" in out
    assert "~$0.00055" in out  # estimated from tokens: 1000*0.25/1e6 + 200*1.5/1e6
    assert "| local | ollama/q |" in out and "| $0.00000 |" in out
