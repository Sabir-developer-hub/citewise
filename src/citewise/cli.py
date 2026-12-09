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
            print(f"  -> {data.name}({args})", file=sys.stderr)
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


def _default_embedder() -> str:
    return "gemini" if (os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")) \
        else "none"


def _fail(e: Exception) -> int:
    """Report provider/network errors without a traceback."""
    name = type(e).__name__
    msg = str(e)
    if "RESOURCE_EXHAUSTED" in msg or "rate_limit" in msg.lower():
        per_day = "PerDay" in msg
        print(f"error: the provider's {'daily' if per_day else 'per-minute'} quota is used up.",
              file=sys.stderr)
        print("hint: each model has its own free-tier quota: try another, e.g. "
              "--model gemini-3.1-flash-lite" + ("" if per_day else ", or wait a minute"),
              file=sys.stderr)
        return 2
    print(f"error: {name}: {msg}", file=sys.stderr)
    if "Authentication" in name or "api_key" in msg.lower():
        print("hint: put ANTHROPIC_API_KEY or GEMINI_API_KEY in a .env file", file=sys.stderr)
    return 2


def cmd_index(args) -> int:
    from citewise.rag import Index, get_embedder

    def progress(msg: str) -> None:
        print(f"  {msg}", file=sys.stderr)

    try:
        embedder = get_embedder(args.embedder)
        if embedder is not None and hasattr(embedder, "progress"):
            embedder.progress = progress
        index, s = Index.build(args.docs, embedder, max_chars=args.chunk_chars,
                               progress=progress)
    except Exception as e:
        return _fail(e)
    emb = index.embedder.name if index.embedder else "keyword-only"
    print(f"indexed {s.files} files -> {s.chunks} chunks ({emb}); "
          f"{s.reused_files} unchanged files reused, {s.embedded_chunks} chunks embedded, "
          f"{s.removed_files} removed")
    return 0


def cmd_search(args) -> int:
    from citewise.rag import Index

    if not Index.exists(args.docs):
        print("no index yet: run `citewise index <folder>` first", file=sys.stderr)
        return 1
    try:
        hits = Index.load(args.docs).search(args.query, k=args.k, mode=args.mode)
    except Exception as e:
        return _fail(e)
    for n, h in enumerate(hits, 1):
        ranks = f"keyword #{h.keyword_rank or '-'}, vector #{h.vector_rank or '-'}"
        print(f"{n}. [{h.chunk.cite}] score {h.score:.4f} ({ranks})")
        preview = " ".join(h.chunk.text.split())[:200]
        print(f"   {preview}\n")
    return 0 if hits else 1


def cmd_eval_retrieval(args) -> int:
    from citewise.evals import check_cases, evaluate, load_cases
    from citewise.rag import Index

    if not Index.exists(args.docs):
        print("no index yet: run `citewise index <folder>` first", file=sys.stderr)
        return 1
    index = Index.load(args.docs)
    cases = load_cases(args.cases)
    problems = check_cases(index, cases)
    if problems:
        print("test set problems:\n  " + "\n  ".join(problems), file=sys.stderr)
        return 1
    ks = [int(k) for k in args.k.split(",")]
    runs: list[tuple[str, str, tuple[float, float] | None]] = [("keyword", "keyword", None)]
    if index.embedder is not None:
        runs.append(("vector", "vector", None))
        for w in args.weights.split(","):
            kw, vec = (float(x) for x in w.split(":"))
            runs.append((f"hybrid {kw:g}:{vec:g}", "hybrid", (kw, vec)))
    try:
        reports = [evaluate(index, cases, label, ks, mode, weights)
                   for label, mode, weights in runs]
    except Exception as e:
        return _fail(e)
    emb = index.embedder.name if index.embedder else "keyword-only"
    print(f"{len(cases)} cases | {len(index.chunks)} chunks | {emb}\n")
    print("| mode | " + " | ".join(f"recall@{k}" for k in ks) + " | MRR |")
    print("|---|" + "---|" * (len(ks) + 1))
    for r in reports:
        print(r.row(ks))
    if args.show_misses:
        for r in reports:
            print(f"\n{r.label}: not ranked first")
            for c in r.misses:
                print(f"  - {c.query!r} (want {c.doc}: {c.must_contain!r})")
    return 0


def _library_tools(docs: str, registry: ToolRegistry) -> None:
    from citewise.rag import Index, SearchTool

    if Index.exists(docs):  # search first: models tend to use tools in the order listed
        index = Index.load(docs)
        if index.is_stale():
            print("  index is out of date: updating", file=sys.stderr)
            index, _ = Index.build(docs, index.embedder, max_chars=index.max_chars)
        registry.register(SearchTool(index).search_documents)
    for fn in DocumentLibrary(docs).tools():
        registry.register(fn)


def main(argv: list[str] | None = None) -> int:
    load_dotenv()
    ap = argparse.ArgumentParser(prog="citewise", description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)

    agent_args = argparse.ArgumentParser(add_help=False)
    agent_args.add_argument("question")
    agent_args.add_argument("--docs", help="folder of documents the agent may read")
    agent_args.add_argument("--no-web", action="store_true",
                            help="no web search or web pages: documents only")
    agent_args.add_argument("--provider", default=os.environ.get("CITEWISE_PROVIDER", "claude"),
                            choices=["claude", "gemini"])
    agent_args.add_argument("--model", help="model id (provider default if omitted)")
    agent_args.add_argument("--effort", default="medium",
                            choices=["low", "medium", "high", "xhigh"])
    agent_args.add_argument("--max-steps", type=int, default=12)
    agent_args.add_argument("--strict", action="store_true",
                            help="exit with code 3 if any citation fails verification")
    agent_args.add_argument("--repairs", type=int, default=1,
                            help="rounds of automatic citation repair (0 to disable)")
    agent_args.add_argument("-v", "--verbose", action="store_true")

    sub.add_parser("ask", parents=[agent_args], help="answer a question with cited sources")
    rep = sub.add_parser("report", parents=[agent_args],
                         help="write a Markdown research report with a checked source list")
    rep.add_argument("--out", default="report.md", help="output file (default report.md)")

    idx = sub.add_parser("index", help="build or update the search index for a folder")
    idx.add_argument("docs")
    idx.add_argument("--embedder", default=_default_embedder(),
                     help="gemini, hash or none (keyword search only)")
    idx.add_argument("--chunk-chars", type=int, default=1200)

    srch = sub.add_parser("search", help="search an indexed folder (no LLM involved)")
    srch.add_argument("query")
    srch.add_argument("--docs", required=True)
    srch.add_argument("-k", type=int, default=5)
    srch.add_argument("--mode", default="auto", choices=["auto", "vector", "keyword", "hybrid"])

    ev = sub.add_parser("eval-retrieval", help="measure search quality on a labelled test set")
    ev.add_argument("--docs", required=True)
    ev.add_argument("--cases", required=True, help="JSONL file of test cases")
    ev.add_argument("-k", default="1,3,5", help="comma-separated cut-offs")
    ev.add_argument("--weights", default="1:1",
                    help="hybrid keyword:vector weights to compare, e.g. 1:1,0.5:1,0.3:1")
    ev.add_argument("--show-misses", action="store_true")

    args = ap.parse_args(argv)
    if args.cmd == "eval-retrieval":
        return cmd_eval_retrieval(args)
    if args.cmd == "index":
        return cmd_index(args)
    if args.cmd == "search":
        return cmd_search(args)

    return cmd_agent(args, ap)


def cmd_agent(args, ap: argparse.ArgumentParser) -> int:
    from citewise.report import REPORT_INSTRUCTIONS, render_report
    from citewise.tools import default_backend, make_web_search
    from citewise.verify import answer_with_verification

    registry = ToolRegistry()
    if args.docs:
        try:
            _library_tools(args.docs, registry)
        except Exception as e:
            return _fail(e)
    if not args.no_web:
        registry.register(make_web_search(default_backend()))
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
    prompt = args.question + (REPORT_INSTRUCTIONS if args.cmd == "report" else "")

    def on_repair(n: int, report) -> None:
        print(f"  [{report.summary()}] -> repair round {n}", file=sys.stderr)

    try:
        result, cites, rounds = answer_with_verification(
            agent, prompt, args.docs, max_repairs=args.repairs, on_repair=on_repair)
    except KeyboardInterrupt:
        return 130
    except Exception as e:
        return _fail(e)

    if args.cmd == "report":
        Path(args.out).write_text(
            render_report(args.question, result, cites, args.provider, args.docs, rounds),
            encoding="utf-8")
        print(f"report written to {args.out}")
    else:
        print(result.answer)
    print(f"\n[{result.summary()}]", file=sys.stderr)
    print(f"[{cites.summary()}]", file=sys.stderr)
    for chk in cites.failed:
        print(f"  ! {chk.citation.raw}: {chk.status} ({chk.detail})", file=sys.stderr)
    if result.status != "done":
        return 1
    return 3 if args.strict and not cites.ok else 0


if __name__ == "__main__":
    raise SystemExit(main())
