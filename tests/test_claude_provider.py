"""Checks the Claude adapter's request/response handling with a stub client (no network)."""

from types import SimpleNamespace as NS

from citewise.providers.claude import ClaudeProvider
from citewise.types import ToolResult, ToolSpec


class StubMessages:
    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []

    def create(self, **kwargs):
        # Snapshot messages: the adapter keeps appending to the same list.
        self.calls.append({**kwargs, "messages": list(kwargs["messages"])})
        return self.responses.pop(0)


def usage(i=100, o=20, cr=0, cw=0):
    return NS(input_tokens=i, output_tokens=o, cache_read_input_tokens=cr,
              cache_creation_input_tokens=cw)


def test_request_shape_and_round_trip():
    thinking = NS(type="thinking", thinking="", signature="sig")
    tool_use = NS(type="tool_use", id="tu_1", name="fetch_url", input={"url": "https://x.org"})
    r1 = NS(content=[thinking, tool_use], stop_reason="tool_use", model="claude-opus-5-5",
            usage=usage(cw=900), stop_details=None)
    r2 = NS(content=[NS(type="text", text="Answer [https://x.org]")], stop_reason="end_turn",
            model="claude-opus-5-5", usage=usage(cr=900), stop_details=None)
    stub = StubMessages([r1, r2])
    client = NS(beta=NS(messages=stub))

    spec = ToolSpec("fetch_url", "Fetch a page.", {"type": "object", "properties": {}})
    convo = ClaudeProvider(client=client, effort="low").start("SYS", [spec])

    t1 = convo.send(user_text="question")
    assert t1.stop == "tool_calls" and t1.tool_calls[0].arguments == {"url": "https://x.org"}
    assert t1.usage.cache_write_tokens == 900

    first = stub.calls[0]
    assert first["model"] == "claude-opus-5-5"
    assert first["system"] == "SYS"
    assert first["tools"][0]["input_schema"] == spec.parameters
    assert first["output_config"] == {"effort": "low"}
    assert first["fallbacks"] == "default"
    assert "temperature" not in first and "thinking" not in first

    t2 = convo.send(tool_results=[ToolResult("tu_1", "page text")])
    assert t2.stop == "done" and t2.text == "Answer [https://x.org]"
    assert t2.usage.cache_read_tokens == 900

    msgs = stub.calls[1]["messages"]
    # The assistant turn is replayed unchanged, thinking block included.
    assert msgs[1] == {"role": "assistant", "content": [thinking, tool_use]}
    assert msgs[2]["content"] == [
        {"type": "tool_result", "tool_use_id": "tu_1", "content": "page text", "is_error": False}
    ]


def test_refusal_and_fallback_model_reported():
    details = NS(category="cyber", explanation="declined")
    r = NS(content=[], stop_reason="refusal", model="claude-opus-4-8", usage=usage(),
           stop_details=details)
    client = NS(beta=NS(messages=StubMessages([r])))
    t = ClaudeProvider(client=client).start("S", []).send(user_text="q")
    assert t.stop == "refusal" and t.refusal_detail == "cyber: declined"
    assert t.model == "claude-opus-4-8"
