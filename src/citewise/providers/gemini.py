"""Google Gemini provider, using the official `google-genai` SDK."""

from __future__ import annotations

import os
import time
import uuid
from typing import Any

from google import genai
from google.genai import types

from citewise.types import StopReason, ToolCall, ToolResult, ToolSpec, Turn, Usage

# Flash-Lite: fast, with the most generous free-tier daily quota. Override per run with --model.
DEFAULT_MODEL = os.environ.get("CITEWISE_GEMINI_MODEL", "gemini-3.1-flash-lite")
REQUEST_TIMEOUT_MS = 120_000

_REFUSALS = {"SAFETY", "BLOCKLIST", "PROHIBITED_CONTENT", "SPII", "RECITATION", "MODEL_ARMOR"}


class GeminiProvider:
    name = "gemini"

    def __init__(
        self,
        model: str = DEFAULT_MODEL,
        effort: str | None = None,  # accepted for CLI symmetry; Gemini decides its own thinking
        max_tokens: int = 16000,
        client: Any = None,
    ) -> None:
        self.model = model
        self.max_tokens = max_tokens
        # Reads GEMINI_API_KEY (or GOOGLE_API_KEY) from the environment.
        self.client = client or genai.Client(
            http_options=types.HttpOptions(
                timeout=REQUEST_TIMEOUT_MS, retry_options=types.HttpRetryOptions(attempts=3)
            )
        )

    def start(self, system: str, tools: list[ToolSpec]) -> GeminiConversation:
        return GeminiConversation(self, system, tools)


class GeminiConversation:
    def __init__(self, provider: GeminiProvider, system: str, tools: list[ToolSpec]) -> None:
        self.p = provider
        decls = [
            types.FunctionDeclaration(
                name=t.name, description=t.description, parameters_json_schema=t.parameters
            )
            for t in tools
        ]
        self.config = types.GenerateContentConfig(
            system_instruction=system,
            tools=[types.Tool(function_declarations=decls)] if decls else None,
            # We run the loop ourselves; never let the SDK call functions on its own.
            automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True),
            max_output_tokens=provider.max_tokens,
        )
        self.contents: list[types.Content] = []
        self._call_names: dict[str, str] = {}

    def send(
        self, *, user_text: str | None = None, tool_results: list[ToolResult] | None = None
    ) -> Turn:
        parts: list[types.Part] = []
        for r in tool_results or []:
            key = "error" if r.is_error else "result"
            # Built directly: older google-genai versions (the newest available on
            # Python 3.10) have no `id` argument on Part.from_function_response.
            parts.append(
                types.Part(
                    function_response=types.FunctionResponse(
                        name=self._call_names.get(r.call_id, "unknown"),
                        response={key: r.content},
                        id=r.call_id,
                    )
                )
            )
        if user_text:
            parts.append(types.Part.from_text(text=user_text))
        if not parts:
            raise ValueError("send() needs user_text or tool_results")
        self.contents.append(types.Content(role="user", parts=parts))

        t0 = time.perf_counter()
        resp = self.p.client.models.generate_content(
            model=self.p.model, contents=self.contents, config=self.config
        )
        latency = time.perf_counter() - t0

        cand = resp.candidates[0] if resp.candidates else None
        content = cand.content if cand and cand.content else None
        if content is not None:
            # Keep the model's content unchanged: thought signatures must be sent back.
            self.contents.append(content)

        text_parts, calls = [], []
        for part in (content.parts if content and content.parts else []):
            if part.function_call:
                fc = part.function_call
                cid = fc.id or f"call_{uuid.uuid4().hex[:12]}"
                self._call_names[cid] = fc.name
                calls.append(ToolCall(id=cid, name=fc.name, arguments=dict(fc.args or {})))
            elif part.text and not part.thought:
                text_parts.append(part.text)

        finish = cand.finish_reason.name if cand and cand.finish_reason else "STOP"
        stop: StopReason
        refusal = None
        if calls:
            stop = "tool_calls"
        elif finish == "MAX_TOKENS":
            stop = "max_tokens"
        elif finish in _REFUSALS or cand is None:
            stop, refusal = "refusal", finish if cand else "prompt blocked"
        else:
            stop = "done"

        um = resp.usage_metadata
        cached = (um.cached_content_token_count or 0) if um else 0
        usage = Usage(
            input_tokens=((um.prompt_token_count or 0) - cached) if um else 0,
            output_tokens=((um.candidates_token_count or 0) + (um.thoughts_token_count or 0))
            if um
            else 0,
            cache_read_tokens=cached,
        )
        return Turn(
            text="".join(text_parts),
            tool_calls=calls,
            stop=stop,
            usage=usage,
            model=resp.model_version or self.p.model,
            latency_s=latency,
            refusal_detail=refusal,
            raw=resp,
        )
