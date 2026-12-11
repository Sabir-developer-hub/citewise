"""Check an answer's citations against what the agent actually read.

Deterministic checks (no LLM):
  1. The citation parses: [file.md:12-18], [file.md:12], [report.pdf:p3] or [https://...].
  2. The source exists and the line range / page is inside it.
  3. The agent saw that passage during the run (read_document, search_documents or
     fetch_url output overlaps the cited range). Citing something never read is the
     classic hallucinated citation.

Whether the passage *supports* the claim needs a judge model: that is milestone 4.
"""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

from citewise.loaders import is_pdf, load_pdf_pages, load_text

Status = Literal["ok", "snippet_only", "not_read", "bad_range", "missing", "not_fetched"]
FAILING: frozenset[str] = frozenset({"not_read", "bad_range", "missing", "not_fetched"})

_BLOCK = re.compile(r"\[([^\[\]\n]{1,500})\](?!\()")  # [...] but not a Markdown link [x](y)
_DOC_REF = re.compile(
    r"^(?P<path>[^\s:][^:]*?):(?:p(?P<page>\d+)|(?P<s>\d+)(?:\s*-\s*(?P<e>\d+))?)$"
)
_URL_REF = re.compile(r"^https?://\S+$")
_SHORT_REF = re.compile(r"^(?:p\d+|\d+(?:\s*-\s*\d+)?)$")
_SPLIT = re.compile(r"\s*[;,]\s+")

# Headers our tools put on their output (see tools/builtin.py and rag/tool.py).
_READ_LINES = re.compile(r"^\[(?P<path>.+?), lines (?P<s>\d+)-(?P<e>\d+) of \d+\]", re.M)
_READ_PAGES = re.compile(r"^\[(?P<path>.+?), pages (?P<s>\d+)-(?P<e>\d+) of \d+\]", re.M)
_SEARCH_HIT = re.compile(r"^\[(?P<ref>[^\]\s]+:(?:p\d+|\d+(?:-\d+)?))\]", re.M)
_FETCHED = re.compile(r"^\[(?P<url>https?://\S+)\]\s*$", re.M)
_WEB_HIT = re.compile(r"^\[(?P<url>https?://\S+)\] ", re.M)


@dataclass(frozen=True)
class Citation:
    raw: str
    kind: Literal["doc", "url"]
    target: str  # document path or URL
    start: int | None = None
    end: int | None = None
    page: int | None = None


@dataclass
class Evidence:
    """What the agent saw during a run."""

    lines: dict[str, list[tuple[int, int]]] = field(default_factory=dict)
    pages: dict[str, set[int]] = field(default_factory=dict)
    fetched: set[str] = field(default_factory=set)
    snippets: set[str] = field(default_factory=set)  # URLs only seen as search results

    def add_lines(self, path: str, s: int, e: int) -> None:
        self.lines.setdefault(path, []).append((s, e))

    def add_pages(self, path: str, s: int, e: int) -> None:
        self.pages.setdefault(path, set()).update(range(s, e + 1))


@dataclass(frozen=True)
class Check:
    citation: Citation
    status: Status
    detail: str = ""


@dataclass
class CitationReport:
    checks: list[Check]

    @property
    def counts(self) -> Counter:
        return Counter(c.status for c in self.checks)

    @property
    def failed(self) -> list[Check]:
        return [c for c in self.checks if c.status in FAILING]

    @property
    def ok(self) -> bool:
        return bool(self.checks) and not self.failed

    def summary(self) -> str:
        if not self.checks:
            return "citations: none found"
        n = len(self.checks)
        parts = [f"{self.counts['ok']}/{n} verified"]
        for status in ("snippet_only", "not_read", "not_fetched", "bad_range", "missing"):
            if self.counts[status]:
                parts.append(f"{self.counts[status]} {status.replace('_', ' ')}")
        return "citations: " + ", ".join(parts)


def _norm_url(url: str) -> str:
    return url.rstrip("/.,);").split("#")[0]


def parse_citations(text: str) -> list[Citation]:
    """All citations in text, in order, without duplicates."""
    seen: set[str] = set()
    out: list[Citation] = []
    for block in _BLOCK.findall(text):
        last_path = None
        for part in _SPLIT.split(block.strip()):
            part = part.strip()
            # Shorthand for the same file: "[notes.md:3, 13-18]" or "[report.pdf:p2, p5]".
            if last_path and _SHORT_REF.match(part):
                part = f"{last_path}:{part}"
            m = _DOC_REF.match(part)
            last_path = m.group("path").strip() if m else None
            if part in seen:
                continue
            if _URL_REF.match(part):
                out.append(Citation(part, "url", _norm_url(part)))
                seen.add(part)
                continue
            if not m:
                continue  # not a citation: e.g. "[x]" checkbox or "[note]"
            seen.add(part)
            path = m.group("path").strip().replace("\\", "/")
            if m.group("page"):
                out.append(Citation(part, "doc", path, page=int(m.group("page"))))
            else:
                s = int(m.group("s"))
                e = int(m.group("e") or s)
                out.append(Citation(part, "doc", path, min(s, e), max(s, e)))
    return out


def collect_evidence(tool_outputs: list[str]) -> Evidence:
    ev = Evidence()
    for out in tool_outputs:
        for m in _READ_LINES.finditer(out):
            ev.add_lines(m["path"], int(m["s"]), int(m["e"]))
        for m in _READ_PAGES.finditer(out):
            ev.add_pages(m["path"], int(m["s"]), int(m["e"]))
        for m in _SEARCH_HIT.finditer(out):
            ref = parse_citations(f"[{m['ref']}]")
            for c in ref:
                if c.page is not None:
                    ev.add_pages(c.target, c.page, c.page)
                elif c.start is not None:
                    ev.add_lines(c.target, c.start, c.end or c.start)
        for m in _FETCHED.finditer(out):
            ev.fetched.add(_norm_url(m["url"]))
        for m in _WEB_HIT.finditer(out):
            ev.snippets.add(_norm_url(m["url"]))
    return ev


def _source_size(root: Path | None, path: str) -> tuple[int | None, str]:
    """(number of lines or pages, error). None size means 'cannot check'."""
    if root is None:
        return None, ""
    p = (root / path).resolve()
    if not p.is_relative_to(root) or not p.is_file():
        return 0, f"no such document: {path}"
    try:
        return (len(load_pdf_pages(p)) if is_pdf(p) else len(load_text(p).splitlines())), ""
    except Exception as e:
        return 0, f"unreadable: {e}"


def check_citations(answer: str, tool_outputs: list[str],
                    library_root: str | Path | None = None) -> CitationReport:
    root = Path(library_root).resolve() if library_root else None
    ev = collect_evidence(tool_outputs)
    sizes: dict[str, tuple[int | None, str]] = {}
    checks: list[Check] = []
    for c in parse_citations(answer):
        if c.kind == "url":
            if c.target in ev.fetched:
                checks.append(Check(c, "ok"))
            elif c.target in ev.snippets:
                checks.append(Check(c, "snippet_only", "seen only as a search-result snippet"))
            else:
                checks.append(Check(c, "not_fetched", "page was never fetched in this run"))
            continue

        if c.target not in sizes:
            sizes[c.target] = _source_size(root, c.target)
        size, err = sizes[c.target]
        if err:
            checks.append(Check(c, "missing", err))
            continue
        if c.page is not None:
            if size is not None and not 1 <= c.page <= size:
                checks.append(Check(c, "bad_range", f"document has {size} pages"))
            elif c.page in ev.pages.get(c.target, set()):
                checks.append(Check(c, "ok"))
            else:
                checks.append(Check(c, "not_read", "that page was not read or returned"))
            continue
        if size is not None and not (1 <= c.start <= c.end <= size):
            checks.append(Check(c, "bad_range", f"document has {size} lines"))
        elif any(s <= c.end and c.start <= e for s, e in ev.lines.get(c.target, [])):
            checks.append(Check(c, "ok"))
        else:
            checks.append(Check(c, "not_read", "those lines were not read or returned"))
    return CitationReport(checks)
