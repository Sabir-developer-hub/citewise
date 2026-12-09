"""Split an answer into cited claims and fetch the exact text each claim cites."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

from citewise.citations import Citation, parse_citations
from citewise.loaders import is_pdf, load_pdf_pages, load_text
from citewise.rag.bm25 import BM25

_CITE_BLOCK = re.compile(r"\s*\[[^\[\]\n]{1,500}\](?!\()")
_SENTENCE_END = re.compile(r"(?<=[.!?])\s+(?=[A-Z*\"'(])")
_MD_PREFIX = re.compile(r"^\s*(?:[-*+]\s+|\d+[.)]\s+|#+\s+|>\s*)")
MAX_DOC_LINES = 40
MAX_WEB_CHARS = 2500


@dataclass
class Claim:
    id: int
    text: str  # the sentence without its citation brackets
    citations: list[Citation] = field(default_factory=list)


@dataclass
class Passage:
    id: str  # e.g. "S1"
    cite: str  # citation as written, e.g. "notes.md:4-6"
    text: str


def _units(answer: str) -> list[str]:
    """Sentences and list items, with citations kept attached to their sentence."""
    out = []
    for line in answer.splitlines():
        line = _MD_PREFIX.sub("", line).strip()
        if not line or set(line) <= set("-*_|: "):
            continue
        out.extend(s.strip() for s in _SENTENCE_END.split(line) if s.strip())
    return out


def extract_claims(answer: str) -> list[Claim]:
    claims: list[Claim] = []
    for unit in _units(answer):
        cites = parse_citations(unit)
        if not cites:
            continue
        text = _CITE_BLOCK.sub("", unit).strip().replace("**", "")
        if text:
            claims.append(Claim(len(claims) + 1, text, cites))
    return claims


def count_uncited_factual(answer: str) -> int:
    """Sentences with numbers or dates but no citation: likely unsupported facts."""
    n = 0
    for unit in _units(answer):
        if not parse_citations(unit) and re.search(r"\d", unit) and len(unit) > 25:
            n += 1
    return n


def _doc_passage(root: Path, c: Citation) -> str:
    p = (root / c.target).resolve()
    if not p.is_relative_to(root) or not p.is_file():
        return ""
    if is_pdf(p):
        pages = load_pdf_pages(p)
        return pages[c.page - 1].text if c.page and 0 < c.page <= len(pages) else ""
    lines = load_text(p).splitlines()
    start = max((c.start or 1), 1)
    end = min(c.end or start, start + MAX_DOC_LINES - 1)
    text = "\n".join(lines[start - 1 : end])
    # A line out of context can mislead: "2. Add a runbook" reads as done unless the
    # judge sees it sits under "## Action items". Show the enclosing section heading.
    heading = next((ln for ln in reversed(lines[: start - 1]) if ln.startswith("#")), "")
    return f"(in section: {heading.lstrip('#').strip()})\n{text}" if heading and text else text


def _web_passage(url: str, tool_outputs: list[str], query: str) -> str:
    """The paragraphs of a fetched page that best match the claims citing it."""
    page = next((o for o in tool_outputs if o.startswith(f"[{url}]")
                 or o.startswith(f"[{url}/]")), "")
    if not page:
        return ""
    paras = [p.strip() for p in re.split(r"\n\s*\n|\n(?=#)", page.split("\n", 1)[-1])
             if len(p.strip()) > 40]
    if not paras:
        return page[:MAX_WEB_CHARS]
    scores = BM25(paras).scores(query)
    best = sorted(range(len(paras)), key=lambda i: -scores[i])
    out, size = [], 0
    for i in best:
        if size + len(paras[i]) > MAX_WEB_CHARS and out:
            break
        out.append(i)
        size += len(paras[i])
    return "\n\n".join(paras[i] for i in sorted(out))[:MAX_WEB_CHARS]


def gather_passages(claims: list[Claim], tool_outputs: list[str],
                    library_root: str | Path | None) -> tuple[list[Passage], dict[int, list[str]]]:
    """Unique cited passages, and for each claim id the passage ids it cites."""
    root = Path(library_root).resolve() if library_root else None
    passages: dict[str, Passage] = {}
    claim_sources: dict[int, list[str]] = {}
    for claim in claims:
        ids = []
        for c in claim.citations:
            if c.raw not in passages:
                if c.kind == "url":
                    query = " ".join(cl.text for cl in claims
                                     if any(x.raw == c.raw for x in cl.citations))
                    text = _web_passage(c.target, tool_outputs, query)
                else:
                    text = _doc_passage(root, c) if root else ""
                passages[c.raw] = Passage(f"S{len(passages) + 1}", c.raw,
                                          text or "(source text unavailable)")
            ids.append(passages[c.raw].id)
        claim_sources[claim.id] = ids
    return list(passages.values()), claim_sources
