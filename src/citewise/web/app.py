"""A small local web UI: ask a question, watch the agent work, read a checked answer.

    citewise serve --docs examples/handbook

The browser only sends a question and two switches; the document folder is fixed when
the server starts, so a page cannot point the agent at other files. Results stream back
as server-sent events: each tool call as it happens, then the final answer.
"""

from __future__ import annotations

import json
import queue
import threading
from collections.abc import Iterator
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import HTMLResponse, StreamingResponse
from pydantic import BaseModel, Field

from citewise.agent import Agent
from citewise.providers import get_provider
from citewise.report import _excerpt
from citewise.tools import ToolRegistry
from citewise.verify import answer_with_verification

INDEX_HTML = (Path(__file__).parent / "index.html").read_text(encoding="utf-8")


class Ask(BaseModel):
    question: str = Field(min_length=1, max_length=2000)
    web: bool = False
    judge: bool = False


def _sse(kind: str, data: dict) -> str:
    return f"event: {kind}\ndata: {json.dumps(data)}\n\n"


def create_app(*, provider: str, docs: str | None, build_registry, make_judge=None,
               model: str | None = None, max_steps: int = 12) -> FastAPI:
    """build_registry(web: bool) -> ToolRegistry; make_judge() -> Judge (optional)."""
    app = FastAPI(title="citewise", docs_url=None, redoc_url=None)
    root = Path(docs).resolve() if docs else None

    @app.get("/", response_class=HTMLResponse)
    def index() -> str:
        return INDEX_HTML

    @app.get("/api/config")
    def config() -> dict:
        shown = model
        if shown is None:  # show the provider's default model name, not just "default"
            try:
                shown = getattr(get_provider(provider), "model", None)
            except Exception:
                shown = None
        return {"provider": provider, "model": shown or "default",
                "docs": Path(docs).name if docs else None}

    @app.post("/api/ask")
    def ask(req: Ask) -> StreamingResponse:
        events: queue.Queue = queue.Queue()

        def on_event(kind: str, data) -> None:
            if kind == "tool_call":
                events.put(("step", {"tool": data.name, "args": data.arguments}))

        def work() -> None:
            try:
                registry: ToolRegistry = build_registry(req.web)
                kwargs = {"model": model} if model else {}
                agent = Agent(get_provider(provider, **kwargs), registry,
                              max_steps=max_steps, on_event=on_event)
                result, cites, rounds = answer_with_verification(
                    agent, req.question, docs,
                    on_repair=lambda n, r: events.put(("repair", {"summary": r.summary()})))
                judgement = None
                if req.judge and make_judge and result.status == "done":
                    events.put(("step", {"tool": "judge", "args": {}}))
                    judgement = make_judge().judge(req.question, result.answer,
                                                   result.tool_outputs, docs)
                sources = []
                for chk in cites.checks:
                    c = chk.citation
                    sources.append({
                        "cite": c.raw, "status": chk.status, "detail": chk.detail,
                        "url": c.target if c.kind == "url" else None,
                        "excerpt": _excerpt(root, c.target, c.start, c.end, c.page)
                        if c.kind == "doc" else "",
                    })
                events.put(("done", {
                    "answer": result.answer,
                    "status": result.status,
                    "sources": sources,
                    "citations": cites.summary(),
                    "repairs": rounds,
                    "judge": None if judgement is None else {
                        "summary": judgement.summary(),
                        "flagged": [{"claim": v.claim, "verdict": v.verdict,
                                     "reason": v.reason, "cites": v.cites}
                                    for v in judgement.claims if v.verdict != "supported"],
                    },
                    "stats": {
                        "model": ", ".join(sorted({s.turn.model for s in result.steps})),
                        "calls": len(result.steps), "tools": len(result.tool_calls),
                        "tokens": result.usage.input_tokens + result.usage.cache_read_tokens
                        + result.usage.output_tokens,
                        "cost": result.cost_usd, "seconds": round(result.latency_s, 1),
                    },
                }))
            except Exception as e:  # shown in the page instead of a broken stream
                msg = str(e)
                if "RESOURCE_EXHAUSTED" in msg or "quota" in msg.lower():
                    msg = "The API key's quota is used up. Try again later or use a paid key."
                events.put(("error", {"message": f"{type(e).__name__}: {msg}"[:500]}))
            finally:
                events.put(None)

        threading.Thread(target=work, daemon=True).start()

        def stream() -> Iterator[str]:
            while (item := events.get()) is not None:
                yield _sse(*item)

        return StreamingResponse(stream(), media_type="text/event-stream",
                                 headers={"Cache-Control": "no-cache"})

    return app
