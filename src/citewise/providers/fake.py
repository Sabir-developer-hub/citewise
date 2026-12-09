"""A scripted provider for tests and offline demos: no network, no API key."""

from __future__ import annotations

from collections.abc import Callable

from citewise.types import ToolResult, ToolSpec, Turn, Usage

Script = Callable[[list[dict]], Turn]


def turn(text: str = "", tool_calls=None, stop=None, tokens=(10, 5)) -> Turn:
    """Helper to build a scripted Turn."""
    tool_calls = tool_calls or []
    return Turn(
        text=text,
        tool_calls=tool_calls,
        stop=stop or ("tool_calls" if tool_calls else "done"),
        usage=Usage(input_tokens=tokens[0], output_tokens=tokens[1]),
        model="fake",
        latency_s=0.0,
    )


class FakeProvider:
    """Replays a fixed list of turns and records everything it was sent."""

    name = "fake"

    def __init__(self, turns: list[Turn]) -> None:
        self.turns = list(turns)
        self.system: str | None = None
        self.tools: list[ToolSpec] = []
        self.received: list[dict] = []

    def start(self, system: str, tools: list[ToolSpec]) -> FakeProvider:
        self.system, self.tools = system, tools
        return self

    def send(
        self, *, user_text: str | None = None, tool_results: list[ToolResult] | None = None
    ) -> Turn:
        self.received.append({"user_text": user_text, "tool_results": tool_results or []})
        if not self.turns:
            raise RuntimeError("FakeProvider ran out of scripted turns")
        return self.turns.pop(0)
