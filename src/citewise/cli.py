"""Command line: `citewise ask "question" --docs ./notes`."""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

from citewise.agent import Agent
from citewise.providers import PROVIDERS, get_provider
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
        print("hint: put ANTHROPIC_API_KEY, GEMINI_API_KEY or OPENAI_API_KEY in a .env file",
              file=sys.stderr)
    elif name == "APIConnectionError" and "11434" in os.environ.get("OLLAMA_HOST", "11434"):
        print("hint: is Ollama running? Start the Ollama app, then `ollama pull <model>`",
              file=sys.stderr)
    elif name == "NotFoundError" and "model" in msg.lower():
        print("hint: model not found; for Ollama run `ollama pull <model>` first",
              file=sys.stderr)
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
    for stream in (sys.stdout, sys.stderr):  # Windows consoles may not encode ✓, ✅ etc.
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="replace")
    ap = argparse.ArgumentParser(prog="citewise", description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)

    agent_args = argparse.ArgumentParser(add_help=False)
    agent_args.add_argument("question")
    agent_args.add_argument("--docs", help="folder of documents the agent may read")
    agent_args.add_argument("--no-web", action="store_true",
                            help="no web search or web pages: documents only")
    agent_args.add_argument("--provider", default=os.environ.get("CITEWISE_PROVIDER", "claude"),
                            choices=PROVIDERS)
    agent_args.add_argument("--model", help="model id (provider default if omitted)")
    agent_args.add_argument("--effort", default="medium",
                            choices=["low", "medium", "high", "xhigh"])
    agent_args.add_argument("--max-steps", type=int, default=12)
    agent_args.add_argument("--strict", action="store_true",
                            help="exit with code 3 if any citation fails verification")
    agent_args.add_argument("--repairs", type=int, default=1,
                            help="rounds of automatic citation repair (0 to disable)")
    agent_args.add_argument("-v", "--verbose", action="store_true")
    judge_help = ("model for the judge (default: CITEWISE_JUDGE_MODEL, or a different "
                  "model than the agent's)")
    judge_args = argparse.ArgumentParser(add_help=False)
    judge_args.add_argument("--judge-model", help=judge_help)
    agent_args.add_argument("--judge-model", help=judge_help)
    agent_args.add_argument("--judge", action="store_true",
                            help="also check that each cited passage supports its claim "
                                 "(one extra model call)")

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

    ea = sub.add_parser("eval-answers", parents=[judge_args],
                        help="run the agent on a question set and score the answers")
    ea.add_argument("--cases", required=True, help="JSONL file of answer cases")
    ea.add_argument("--docs", help="document folder (omit for web-only cases)")
    ea.add_argument("--no-web", action="store_true")
    ea.add_argument("--provider", default=os.environ.get("CITEWISE_PROVIDER", "claude"),
                    choices=PROVIDERS)
    ea.add_argument("--model")
    ea.add_argument("--effort", default="medium", choices=["low", "medium", "high", "xhigh"])
    ea.add_argument("--max-steps", type=int, default=12)
    ea.add_argument("--repairs", type=int, default=1)
    ea.add_argument("--only", help="comma-separated case ids to run")
    ea.add_argument("--out", default="eval-results", help="folder for results.jsonl and "
                                                         "scorecard.md (resumes if present)")
    ea.add_argument("--fresh", action="store_true", help="ignore earlier results in --out")
    ea.add_argument("--rejudge", action="store_true",
                    help="score saved answers again with the current judge (agent not re-run)")
    ea.add_argument("--min-fact-recall", type=float,
                    help="exit with code 3 if fact recall is below this (0-1), for CI")
    ea.add_argument("--min-supported", type=float,
                    help="exit with code 3 if the share of supported claims is below this")

    ej = sub.add_parser("eval-judge", parents=[judge_args],
                        help="measure the judge against hand-labelled claim verdicts")
    ej.add_argument("--cases", required=True)
    ej.add_argument("--docs", required=True)
    ej.add_argument("--provider", default=os.environ.get("CITEWISE_PROVIDER", "claude"),
                    choices=PROVIDERS)
    ej.add_argument("--max-false-passes", type=int,
                    help="exit with code 3 if more bad claims than this are judged supported")

    sv = sub.add_parser("serve", parents=[judge_args],
                        help="local web UI: ask questions in the browser")
    sv.add_argument("--docs", help="document folder the agent may read (fixed for the server)")
    sv.add_argument("--provider", default=os.environ.get("CITEWISE_PROVIDER", "claude"),
                    choices=PROVIDERS)
    sv.add_argument("--model")
    sv.add_argument("--host", default="127.0.0.1",
                    help="address to listen on (default: this computer only)")
    sv.add_argument("--port", type=int, default=8000)

    cr = sub.add_parser("compare-runs", help="compare saved eval-answers runs side by side")
    cr.add_argument("runs", nargs="+", help="eval-answers output folders")

    args = ap.parse_args(argv)
    if args.cmd == "serve":
        return cmd_serve(args)
    if args.cmd == "compare-runs":
        from citewise.evals.answers import compare_table, load_results

        runs = {}
        for folder in args.runs:
            results = list(load_results(Path(folder) / "results.jsonl").values())
            if not results:
                print(f"warning: no results in {folder}", file=sys.stderr)
                continue
            runs[Path(folder).name] = results
        print(compare_table(runs))
        return 0 if runs else 1
    if args.cmd == "eval-judge":
        from citewise.evals.judge_calibration import calibrate, load_calibration

        try:
            report = calibrate(load_calibration(args.cases), _make_judge(args), args.docs,
                               progress=lambda m: print(f"  {m}", file=sys.stderr))
        except Exception as e:
            return _fail(e)
        print(report.table())
        fp, _ = report.false_pass
        if report.errors:
            return 1
        return 3 if args.max_false_passes is not None and fp > args.max_false_passes else 0
    if args.cmd == "eval-retrieval":
        return cmd_eval_retrieval(args)
    if args.cmd == "eval-answers":
        return cmd_eval_answers(args)
    if args.cmd == "index":
        return cmd_index(args)
    if args.cmd == "search":
        return cmd_search(args)

    return cmd_agent(args, ap)


JUDGE_DEFAULTS = {"gemini": "gemini-3.5-flash-lite"}  # different model, separate quota


def _make_judge(args):
    from citewise.evals.judge import Judge

    model = args.judge_model or os.environ.get("CITEWISE_JUDGE_MODEL") \
        or JUDGE_DEFAULTS.get(args.provider)
    kwargs = {"model": model} if model else {}
    return Judge(get_provider(args.provider, **kwargs))


def _build_registry(args) -> ToolRegistry:
    from citewise.tools import default_backend, make_web_search

    registry = ToolRegistry()
    if args.docs:
        _library_tools(args.docs, registry)
    if not args.no_web:
        registry.register(make_web_search(default_backend()))
        registry.register(fetch_url)
    return registry


def cmd_serve(args) -> int:
    try:
        import uvicorn

        from citewise.web.app import create_app
    except ImportError:
        print('error: the web UI needs extra packages: pip install -e ".[web]"', file=sys.stderr)
        return 2
    if args.docs and not Path(args.docs).is_dir():
        print(f"error: --docs {args.docs} is not a folder", file=sys.stderr)
        return 2

    def build_registry(web: bool) -> ToolRegistry:
        return _build_registry(argparse.Namespace(docs=args.docs, no_web=not web))

    app = create_app(provider=args.provider, docs=args.docs, build_registry=build_registry,
                     make_judge=lambda: _make_judge(args), model=args.model)
    print(f"citewise UI on http://{args.host}:{args.port}  (Ctrl+C to stop)", file=sys.stderr)
    uvicorn.run(app, host=args.host, port=args.port, log_level="warning")
    return 0


def cmd_eval_answers(args) -> int:
    from citewise.evals.answers import load_answer_cases, run_eval, scorecard

    cases = load_answer_cases(args.cases)
    if args.only:
        wanted = set(args.only.split(","))
        cases = [c for c in cases if c.id in wanted]
    try:
        registry = _build_registry(args)
        judge = _make_judge(args)
    except Exception as e:
        return _fail(e)
    if not registry.specs:
        print("no tools enabled: pass --docs and/or allow the web", file=sys.stderr)
        return 2
    kwargs = {"effort": args.effort}
    if args.model:
        kwargs["model"] = args.model

    def make_agent() -> Agent:
        return Agent(get_provider(args.provider, **kwargs), registry,
                     max_steps=args.max_steps)

    out = Path(args.out)
    results = run_eval(cases, make_agent, judge, args.docs, out, args.repairs, args.fresh,
                       progress=lambda m: print(m, file=sys.stderr),
                       rejudge_saved=args.rejudge)
    card = scorecard(results, f"Answer eval: {Path(args.cases).name}")
    (out / "scorecard.md").write_text(card, encoding="utf-8")
    print(card)
    missing = len(cases) - len(results)
    if missing:
        print(f"{missing} case(s) not finished: re-run the same command to resume.",
              file=sys.stderr)
        return 1

    facts = [(sum(r.facts_present), len(r.facts)) for r in results if r.answerable]
    recall = sum(a for a, _ in facts) / max(1, sum(b for _, b in facts))
    claims = [c for r in results for c in r.claims]
    supported = sum(c["verdict"] == "supported" for c in claims) / max(1, len(claims))
    failed = []
    if args.min_fact_recall is not None and recall < args.min_fact_recall:
        failed.append(f"fact recall {recall:.0%} < {args.min_fact_recall:.0%}")
    if args.min_supported is not None and supported < args.min_supported:
        failed.append(f"supported claims {supported:.0%} < {args.min_supported:.0%}")
    for f in failed:
        print(f"FAIL: {f}", file=sys.stderr)
    return 3 if failed else 0


def cmd_agent(args, ap: argparse.ArgumentParser) -> int:
    from citewise.report import REPORT_INSTRUCTIONS, render_report
    from citewise.verify import answer_with_verification

    try:
        registry = _build_registry(args)
    except Exception as e:
        return _fail(e)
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

    judgement = None
    if args.judge and result.status == "done":
        try:
            judgement = _make_judge(args).judge(args.question, result.answer,
                                                result.tool_outputs, args.docs)
        except Exception as e:
            print(f"  judge failed: {e}", file=sys.stderr)

    if args.cmd == "report":
        Path(args.out).write_text(
            render_report(args.question, result, cites, args.provider, args.docs, rounds,
                          judgement),
            encoding="utf-8")
        print(f"report written to {args.out}")
    else:
        print(result.answer)
    print(f"\n[{result.summary()}]", file=sys.stderr)
    print(f"[{cites.summary()}]", file=sys.stderr)
    for chk in cites.failed:
        print(f"  ! {chk.citation.raw}: {chk.status} ({chk.detail})", file=sys.stderr)
    if judgement is not None:
        print(f"[{judgement.summary()}]", file=sys.stderr)
        for c in judgement.claims:
            if c.verdict != "supported":
                print(f"  ! {c.verdict}: {c.claim[:90]} -- {c.reason}", file=sys.stderr)
    if result.status != "done":
        return 1
    return 3 if args.strict and not cites.ok else 0


if __name__ == "__main__":
    raise SystemExit(main())
