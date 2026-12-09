from citewise.agent import Agent
from citewise.pricing import cost_usd
from citewise.providers.fake import FakeProvider, turn
from citewise.tools import ToolRegistry
from citewise.types import ToolCall, Usage


def add(a: int, b: int) -> int:
    """Add two integers."""
    return a + b


def boom() -> str:
    """Always fails."""
    raise RuntimeError("kaput")


def test_answers_without_tools():
    agent = Agent(FakeProvider([turn("42")]), ToolRegistry([add]))
    r = agent.run("q")
    assert (r.answer, r.status, len(r.steps)) == ("42", "done", 1)


def test_runs_tool_then_answers_and_sums_usage():
    p = FakeProvider([
        turn(tool_calls=[ToolCall("c1", "add", {"a": 2, "b": 3})]),
        turn("five"),
    ])
    r = Agent(p, ToolRegistry([add])).run("2+3?")
    assert r.answer == "five"
    assert p.received[1]["tool_results"][0].content == "5"
    assert r.usage == Usage(input_tokens=20, output_tokens=10)
    assert r.cost_usd == 0.0


def test_parallel_calls_return_in_order_in_one_message():
    calls = [ToolCall(f"c{i}", "add", {"a": i, "b": i}) for i in range(5)]
    p = FakeProvider([turn(tool_calls=calls), turn("ok")])
    Agent(p, ToolRegistry([add])).run("q")
    results = p.received[1]["tool_results"]
    assert [r.call_id for r in results] == [c.id for c in calls]
    assert [r.content for r in results] == ["0", "2", "4", "6", "8"]


def test_tool_errors_go_back_to_model_not_crash():
    p = FakeProvider([
        turn(tool_calls=[
            ToolCall("c1", "boom", {}),
            ToolCall("c2", "nope", {}),
            ToolCall("c3", "add", {"a": "x", "b": 1}),
        ]),
        turn("recovered"),
    ])
    r = Agent(p, ToolRegistry([add, boom])).run("q")
    res = p.received[1]["tool_results"]
    assert all(x.is_error for x in res)
    assert "kaput" in res[0].content and "Unknown tool" in res[1].content
    assert "should be integer" in res[2].content
    assert r.answer == "recovered"


def test_step_limit():
    looping = [turn(tool_calls=[ToolCall(f"c{i}", "add", {"a": 1, "b": 1})]) for i in range(10)]
    r = Agent(FakeProvider(looping), ToolRegistry([add]), max_steps=3).run("q")
    assert r.status == "max_steps" and len(r.steps) == 3


def test_refusal_status():
    t = turn(stop="refusal")
    t.refusal_detail = "cyber: declined"
    r = Agent(FakeProvider([t]), ToolRegistry([add])).run("q")
    assert r.status == "refusal" and "declined" in r.answer


def test_cost_table():
    u = Usage(input_tokens=1_000_000, output_tokens=100_000, cache_read_tokens=1_000_000)
    assert abs(cost_usd("claude-opus-5-5", u) - (4.00 + 2.00 + 0.20)) < 1e-9
    assert cost_usd("unknown-model", u) is None
