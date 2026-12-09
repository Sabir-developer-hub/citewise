"""The provider interface.

Each provider keeps the conversation in its own native format, so nothing
provider-specific (thinking blocks, cache markers, fallback blocks) is lost
by converting history back and forth. The agent loop only ever sees `Turn`s.
"""

from __future__ import annotations

from typing import Protocol

from citewise.types import ToolResult, ToolSpec, Turn


class Conversation(Protocol):
    def send(
        self, *, user_text: str | None = None, tool_results: list[ToolResult] | None = None
    ) -> Turn:
        """Send a user message or tool results and return the model's next turn."""
        ...


class Provider(Protocol):
    name: str

    def start(self, system: str, tools: list[ToolSpec]) -> Conversation:
        """Begin a new conversation with a system prompt and a fixed tool set."""
        ...
