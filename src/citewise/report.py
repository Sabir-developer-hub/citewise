"""Turn an agent run into a Markdown report with a checked source list."""

from __future__ import annotations

import datetime as dt
from pathlib import Path

from citewise.agent import AgentResult
from citewise.citations import CitationReport
from citewise.loaders import is_pdf, load_pdf_pages, load_text

REPORT_INSTRUCTIONS = """

Write the answer as a structured Markdown report:
- Start with a level-1 title, then an "Executive summary" of 3-5 bullet points.
- Then sections with level-2 headings covering the question in depth.
- Cite every factual statement inline with the exact source, as instructed.
- End with "Open questions": what the sources do not answer.
Do not add a sources list: it is generated automatically."""

_ICON = {"ok": "✅", "snippet_only": "⚠️", "not_read": "❌", "not_fetched": "❌",
         "bad_range": "❌", "missing": "❌"}


def _excerpt(root: Path | None, target: str, start: int | None, end: int | None,
             page: int | None, limit: int = 240) -> str:
    if root is None:
        return ""
    p = (root / target).resolve()
    if not p.is_relative_to(root) or not p.is_file():
        return ""
    try:
        if is_pdf(p):
            pages = load_pdf_pages(p)
            text = pages[page - 1].text if page and 0 < page <= len(pages) else ""
        else:
            lines = load_text(p).splitlines()
            text = "\n".join(lines[(start or 1) - 1 : end or start or 1])
    except Exception:
        return ""
    text = " ".join(text.split())
    return text if len(text) <= limit else text[: limit - 1] + "…"


def render_report(question: str, result: AgentResult, citations: CitationReport,
                  provider: str, library_root: str | Path | None = None,
                  repairs: int = 0, judgement=None) -> str:
    root = Path(library_root).resolve() if library_root else None
    models = sorted({s.turn.model for s in result.steps})
    lines = [result.answer.strip(), "", "---", "", "## Sources", ""]
    if not citations.checks:
        lines.append("_No citations found in the report._")
    for n, chk in enumerate(citations.checks, 1):
        c = chk.citation
        note = f" ({chk.detail})" if chk.detail else ""
        lines.append(f"{n}. {_ICON[chk.status]} `{c.raw}`{note}")
        quote = _excerpt(root, c.target, c.start, c.end, c.page) if c.kind == "doc" else ""
        if quote:
            lines.append(f"   > {quote}")
    cost = f"${result.cost_usd:.4f}" if result.cost_usd is not None else "n/a"
    lines += [
        "",
        "## Verification",
        "",
        f"- {citations.summary()}"
        + (f" (after {repairs} automatic repair round{'s' if repairs > 1 else ''})"
           if repairs else ""),
        "- ✅ the agent read the cited passage in this run · ⚠️ seen only as a search snippet "
        "· ❌ never read, out of range or missing",
        "- Citation checks confirm *where* a claim comes from, not that the passage supports it.",
        *_claim_section(judgement),
        "",
        "## Run details",
        "",
        f"- Question: {question}",
        f"- Generated: {dt.datetime.now().strftime('%Y-%m-%d %H:%M')}",
        f"- Provider / model: {provider} / {', '.join(models)}",
        f"- {len(result.steps)} model calls, {len(result.tool_calls)} tool calls, "
        f"{result.usage.input_tokens + result.usage.cache_read_tokens:,} input / "
        f"{result.usage.output_tokens:,} output tokens, cost {cost}, "
        f"{result.latency_s:.1f}s",
    ]
    return "\n".join(lines) + "\n"


_VERDICT_ICON = {"supported": "✅", "partial": "⚠️", "unsupported": "❌"}


def _claim_section(judgement) -> list[str]:
    """Judge results: the summary plus one line per claim that is not fully supported."""
    if judgement is None:
        return []
    head = f"- {judgement.summary()}" + (f" · judge: {judgement.model}" if judgement.model else "")
    out = ["", "## Claim support (judge model)", "", head]
    for c in judgement.claims:
        if c.verdict != "supported":
            out.append(f"- {_VERDICT_ICON[c.verdict]} {c.verdict}: \"{c.claim}\" "
                       f"[{', '.join(c.cites)}]: {c.reason}")
    return out
