"""Checks the Gemini adapter with a stub client (no network)."""

from types import SimpleNamespace as NS

from google.genai import types

from citewise.providers.gemini import GeminiProvider
from citewise.types import ToolResult, ToolSpec


class StubModels:
    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []

    def generate_content(self, *, model, contents, config):
        self.calls.append({"model": model, "contents": list(contents), "config": config})
        return self.responses.pop(0)


def response(parts, finish="STOP", prompt=100, out=10, cached=0, thoughts=5):
    content = types.Content(role="model", parts=parts)
    cand = NS(content=content, finish_reason=types.FinishReason[finish])
    um = NS(prompt_token_count=prompt, candidates_token_count=out,
            cached_content_token_count=cached, thoughts_token_count=thoughts)
    return NS(candidates=[cand], usage_metadata=um, model_version="gemini-test")


def test_tool_round_trip_keeps_model_content():
    call_part = types.Part(
        function_call=types.FunctionCall(id="fc1", name="read_document", args={"path": "a.md"}),
        thought_signature=b"sig",
    )
    stub = StubModels([
        response([call_part], cached=40),
        response([types.Part(text="thinking...", thought=True), types.Part(text="Done [a.md:1]")]),
    ])
    spec = ToolSpec("read_document", "Read.", {"type": "object", "properties": {}})
    convo = GeminiProvider(client=NS(models=stub)).start("SYS", [spec])

    t1 = convo.send(user_text="q")
    assert t1.stop == "tool_calls"
    assert t1.tool_calls[0].name == "read_document" and t1.tool_calls[0].id == "fc1"
    u = t1.usage
    assert (u.input_tokens, u.cache_read_tokens, u.output_tokens) == (60, 40, 15)
    cfg = stub.calls[0]["config"]
    assert cfg.system_instruction == "SYS" and cfg.automatic_function_calling.disable

    t2 = convo.send(tool_results=[ToolResult("fc1", "1: hello")])
    assert t2.stop == "done" and t2.text == "Done [a.md:1]"  # thought text excluded

    sent = stub.calls[1]["contents"]
    assert sent[1].parts[0].thought_signature == b"sig"  # model turn replayed unchanged
    fr = sent[2].parts[0].function_response
    assert (fr.name, fr.id, fr.response) == ("read_document", "fc1", {"result": "1: hello"})


def test_safety_block_is_refusal():
    stub = StubModels([response([], finish="SAFETY")])
    t = GeminiProvider(client=NS(models=stub)).start("S", []).send(user_text="q")
    assert t.stop == "refusal" and t.refusal_detail == "SAFETY"
