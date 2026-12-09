"""Command line: `citewise ask "question" --docs ./notes`."""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

from citewise.agent import Agent
from citewise.providers import get_provider
from citewise.tools import DocumentLibrary, ToolRegistry, fetch_url
from citewise.types import ToolCall, ToolResult


def _printer(verbose: bool):
    def on_event(kind: str, data: object) -> None:
        if kind == "tool_call" and isinstance(data, ToolCall):
            args = ", ".join(f"{k}={v!r}" for k, v in data.arguments.items())
            print(f"  → {data.name}({args})", file=sys.stderr)
        elif kind == "tool_result" and isinstance(data, ToolResult) and (verbose or data.is_error):
            tag = "error" if data.is_error else "result"
            print(f"    {tag}: {data.content[:200]!r}", file=sys.stderr)

    return on_event


def load_dotenv(path: str | Path = ".env") -> None:
    """Load KEY=VALUE lines from a .env file into os.environ (existing values win)."""
    p = Path(path)
    if not p.is_file():
        return
    for line in p.read_text(encoding="utf-8-sig").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


def main(argv: list[str] | None = None) -> int:
    load_dotenv()
    ap = argparse.ArgumentParser(prog="citewise", description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)
    ask = sub.add_parser("ask", help="answer a question with cited sources")
    ask.add_argument("question")
    ask.add_argument("--docs", help="folder of documents the agent may read")
    ask.add_argument("--no-web", action="store_true", help="do not allow fetching web pages")
    ask.add_argument("--provider", default=os.environ.get("CITEWISE_PROVIDER", "claude"),
                     choices=["claude", "gemini"])
    ask.add_argument("--model", help="model id (provider default if omitted)")
    ask.add_argument("--effort", default="medium", choices=["low", "medium", "high", "xhigh"])
    ask.add_argument("--max-steps", type=int, default=12)
    ask.add_argument("-v", "--verbose", action="store_true")
    args = ap.parse_args(argv)

    registry = ToolRegistry()
    if args.docs:
        for fn in DocumentLibrary(args.docs).tools():
            registry.register(fn)
    if not args.no_web:
        registry.register(fetch_url)
    if not registry.specs:
        ap.error("no tools enabled: pass --docs and/or allow the web")

    kwargs = {"effort": args.effort}
    if args.model:
        kwargs["model"] = args.model
    agent = Agent(
        get_provider(args.provider, **kwargs),
        registry,
        max_steps=args.max_steps,
        on_event=_printer(args.verbose),
    )
    try:
        result = agent.run(args.question)
    except KeyboardInterrupt:
        return 130
    except Exception as e:  # report provider/network errors without a traceback
        name = type(e).__name__
        print(f"error: {name}: {e}", file=sys.stderr)
        if "Authentication" in name or "api_key" in str(e).lower():
            print("hint: put ANTHROPIC_API_KEY or GEMINI_API_KEY in a .env file", file=sys.stderr)
        return 2
    print(result.answer)
    print(f"\n[{result.summary()}]", file=sys.stderr)
    return 0 if result.status == "done" else 1


if __name__ == "__main__":
    raise SystemExit(main())
