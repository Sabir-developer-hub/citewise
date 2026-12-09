"""Claude provider, using the official Anthropic Python SDK."""

from __future__ import annotations

import time
from typing import Any

import anthropic

from citewise.types import StopReason, ToolCall, ToolResult, ToolSpec, Turn, Usage

DEFAULT_MODEL = "claude-opus-5-5"
FALLBACK_BETA = "server-side-fallback-2026-07-01"

_STOP_MAP: dict[str, StopReason] = {
    "end_turn": "done",
    "stop_sequence": "done",
    "tool_use": "tool_calls",
    "max_tokens": "max_tokens",
    "refusal": "refusal",
}


class ClaudeProvider:
    name = "claude"

    def __init__(
        self,
        model: str = DEFAULT_MODEL,
        effort: str = "medium",
        max_tokens: int = 16000,
        client: anthropic.Anthropic | None = None,
    ) -> None:
        self.model = model
        self.effort = effort
        self.max_tokens = max_tokens
        # The zero-arg client reads ANTHROPIC_API_KEY or an `ant auth login` profile.
        self.client = client or anthropic.Anthropic()

    def start(self, system: str, tools: list[ToolSpec]) -> ClaudeConversation:
        return ClaudeConversation(self, system, tools)


class ClaudeConversation:
    def __init__(self, provider: ClaudeProvider, system: str, tools: list[ToolSpec]) -> None:
        self.p = provider
        self.system = system
        # Tool order is fixed for the whole conversation so the prompt cache stays valid.
        self.tools = [
            {"name": t.name, "description": t.description, "input_schema": t.parameters}
            for t in tools
        ]
        self.messages: list[dict[str, Any]] = []

    def send(
        self, *, user_text: str | None = None, tool_results: list[ToolResult] | None = None
    ) -> Turn:
        content: list[dict[str, Any]] = [
            {
                "type": "tool_result",
                "tool_use_id": r.call_id,
                "content": r.content,
                "is_error": r.is_error,
            }
            for r in tool_results or []
        ]
        if user_text:
            content.append({"type": "text", "text": user_text})
        if not content:
            raise ValueError("send() needs user_text or tool_results")
        # All tool results for one assistant turn go back in a single user message.
        self.messages.append({"role": "user", "content": content})

        t0 = time.perf_counter()
        resp = self.p.client.beta.messages.create(
            model=self.p.model,
            max_tokens=self.p.max_tokens,
            system=self.system,
            tools=self.tools,
            messages=self.messages,
            output_config={"effort": self.p.effort},
            cache_control={"type": "ephemeral"},
            # If a safety classifier declines, the API re-runs the request on a
            # fallback model chosen by refusal category instead of just stopping.
            betas=[FALLBACK_BETA],
            fallbacks="default",
        )
        latency = time.perf_counter() - t0

        # Append the full content (thinking, tool_use, fallback blocks) unchanged:
        # the API needs those blocks back exactly as it sent them.
        self.messages.append({"role": "assistant", "content": resp.content})

        text = "".join(b.text for b in resp.content if b.type == "text")
        calls = [
            ToolCall(id=b.id, name=b.name, arguments=dict(b.input))
            for b in resp.content
            if b.type == "tool_use"
        ]
        stop = _STOP_MAP.get(resp.stop_reason or "end_turn", "done")
        refusal = None
        if stop == "refusal" and getattr(resp, "stop_details", None):
            d = resp.stop_details
            refusal = f"{d.category}: {d.explanation}"

        u = resp.usage
        usage = Usage(
            input_tokens=u.input_tokens or 0,
            output_tokens=u.output_tokens or 0,
            cache_read_tokens=getattr(u, "cache_read_input_tokens", 0) or 0,
            cache_write_tokens=getattr(u, "cache_creation_input_tokens", 0) or 0,
        )
        return Turn(
            text=text,
            tool_calls=calls,
            stop=stop,
            usage=usage,
            model=resp.model,  # may differ from the requested model after a fallback
            latency_s=latency,
            refusal_detail=refusal,
            raw=resp,
        )
