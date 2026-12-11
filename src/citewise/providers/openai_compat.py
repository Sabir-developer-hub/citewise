"""OpenAI-compatible provider: OpenAI itself, and any server speaking the Chat Completions API.

That covers local models through Ollama (`--provider ollama`), and also LM Studio, vLLM,
Groq, OpenRouter and others by pointing OPENAI_BASE_URL at them (`--provider openai`).

Native history here is simply the Chat Completions message list. Assistant messages are
replayed with their tool calls and ids unchanged, so tool results always match up.
"""

from __future__ import annotations

import json
import os
import time
from dataclasses import dataclass
from typing import Any

from openai import OpenAI

from citewise.types import StopReason, ToolCall, ToolResult, ToolSpec, Turn, Usage


@dataclass(frozen=True)
class Preset:
    name: str
    default_model: str
    base_url: str | None  # None: the SDK default (or OPENAI_BASE_URL)
    api_key_env: str | None
    timeout_s: float
    reasoning: bool  # send reasoning_effort (OpenAI reasoning models only)
    model_prefix: str = ""  # tags the model name in Turn.model, e.g. for pricing


PRESETS = {
    "openai": Preset(
        "openai", os.environ.get("CITEWISE_OPENAI_MODEL", "gpt-5.4-mini"),
        None, "OPENAI_API_KEY", 120, reasoning=True),
    "ollama": Preset(
        "ollama", os.environ.get("CITEWISE_OLLAMA_MODEL", "qwen3:4b"),
        os.environ.get("OLLAMA_HOST", "http://localhost:11434").rstrip("/") + "/v1",
        None, 900, reasoning=False, model_prefix="ollama/"),  # CPU inference is slow
}


def _supports_reasoning(model: str) -> bool:
    return model.startswith(("gpt-5", "o1", "o3", "o4"))


class OpenAICompatProvider:
    def __init__(
        self,
        preset: str = "openai",
        model: str | None = None,
        effort: str | None = None,
        max_tokens: int = 16000,
        client: Any = None,
    ) -> None:
        self.preset = PRESETS[preset]
        self.name = self.preset.name
        self.model = model or self.preset.default_model
        self.effort = effort
        self.max_tokens = max_tokens
        if client is None:
            kwargs: dict[str, Any] = {"timeout": self.preset.timeout_s, "max_retries": 2}
            if self.preset.base_url:
                kwargs["base_url"] = self.preset.base_url
            if self.preset.api_key_env is None:
                kwargs["api_key"] = "not-needed"  # local servers ignore the key
            client = OpenAI(**kwargs)  # otherwise reads OPENAI_API_KEY / OPENAI_BASE_URL
        self.client = client

    def start(self, system: str, tools: list[ToolSpec]) -> OpenAICompatConversation:
        return OpenAICompatConversation(self, system, tools)


class OpenAICompatConversation:
    def __init__(self, provider: OpenAICompatProvider, system: str,
                 tools: list[ToolSpec]) -> None:
        self.p = provider
        self.messages: list[dict[str, Any]] = [{"role": "system", "content": system}]
        self.tools = [
            {"type": "function",
             "function": {"name": t.name, "description": t.description,
                          "parameters": t.parameters}}
            for t in tools
        ]

    def _request(self) -> dict[str, Any]:
        p = self.p
        req: dict[str, Any] = {"model": p.model, "messages": self.messages}
        if self.tools:
            req["tools"] = self.tools
        if p.preset.name == "openai":
            req["max_completion_tokens"] = p.max_tokens
        else:
            req["max_tokens"] = p.max_tokens
        if p.preset.reasoning and p.effort and _supports_reasoning(p.model):
            req["reasoning_effort"] = p.effort
        return req

    def send(
        self, *, user_text: str | None = None, tool_results: list[ToolResult] | None = None
    ) -> Turn:
        # Tool results must directly follow the assistant message that asked for them.
        for r in tool_results or []:
            content = f"ERROR: {r.content}" if r.is_error else r.content
            self.messages.append({"role": "tool", "tool_call_id": r.call_id, "content": content})
        if user_text:
            self.messages.append({"role": "user", "content": user_text})
        if not tool_results and not user_text:
            raise ValueError("send() needs user_text or tool_results")

        t0 = time.perf_counter()
        resp = self.p.client.chat.completions.create(**self._request())
        latency = time.perf_counter() - t0

        choice = resp.choices[0] if resp.choices else None
        msg = choice.message if choice else None
        calls: list[ToolCall] = []
        replay: list[dict[str, Any]] = []
        for tc in (msg.tool_calls or []) if msg else []:
            fn = getattr(tc, "function", None)
            if fn is None:  # custom (non-function) tool calls are not used here
                continue
            raw = fn.arguments or "{}"
            try:
                args = json.loads(raw)
                if not isinstance(args, dict):
                    raise ValueError("arguments must be a JSON object")
            except (ValueError, json.JSONDecodeError):
                # Small local models sometimes emit broken JSON. Passing it through as an
                # unknown argument makes the registry reject it, so the model sees an error
                # and can retry instead of the run crashing.
                args = {"_invalid_json": raw}
            calls.append(ToolCall(id=tc.id, name=fn.name, arguments=args))
            replay.append({"id": tc.id, "type": "function",
                           "function": {"name": fn.name, "arguments": raw}})

        text = (msg.content or "") if msg else ""
        assistant: dict[str, Any] = {"role": "assistant", "content": text or None}
        if replay:
            assistant["tool_calls"] = replay
        if msg is not None:
            self.messages.append(assistant)

        finish = choice.finish_reason if choice else None
        refusal = getattr(msg, "refusal", None) if msg else None
        stop: StopReason
        if calls:
            stop = "tool_calls"
        elif refusal or finish == "content_filter" or choice is None:
            stop = "refusal"
            refusal = refusal or finish or "no response"
        elif finish == "length":
            stop = "max_tokens"
        else:
            stop = "done"

        u = resp.usage
        details = getattr(u, "prompt_tokens_details", None) if u else None
        cached = (getattr(details, "cached_tokens", 0) or 0) if details else 0
        usage = Usage(
            input_tokens=((u.prompt_tokens or 0) - cached) if u else 0,
            output_tokens=(u.completion_tokens or 0) if u else 0,  # includes reasoning tokens
            cache_read_tokens=cached,
        )
        return Turn(
            text=text,
            tool_calls=calls,
            stop=stop,
            usage=usage,
            model=self.p.preset.model_prefix + (resp.model or self.p.model),
            latency_s=latency,
            refusal_detail=refusal if stop == "refusal" else None,
            raw=resp,
        )
