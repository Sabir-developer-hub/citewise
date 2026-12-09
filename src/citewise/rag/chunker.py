"""Split documents into retrieval chunks that remember their exact line ranges."""

from __future__ import annotations

import re
from dataclasses import dataclass

_MD_HEADING = re.compile(r"^(#{1,6})\s+(.*\S)\s*$")
_PY_DEF = re.compile(r"^(\s*)(?:async\s+def|def|class)\s+(\w+)")
MARKDOWN_SUFFIXES = (".md", ".markdown")
CHUNKER_VERSION = 4  # bump when chunking changes, so saved indexes are rebuilt


def _md_heading(line: str) -> tuple[int, str] | None:
    m = _MD_HEADING.match(line)
    return (len(m.group(1)), m.group(2)) if m else None


def _py_heading(line: str) -> tuple[int, str] | None:
    """Treat class/def lines as section headings; indentation gives the nesting level."""
    m = _PY_DEF.match(line)
    if not m:
        return None
    indent = len(m.group(1).expandtabs(4))
    return (indent // 4 + 1, m.group(2))


def _heading_finder(doc: str):
    lower = doc.lower()
    if lower.endswith(MARKDOWN_SUFFIXES):
        return _md_heading
    if lower.endswith(".py"):
        return _py_heading
    return lambda line: None


@dataclass(frozen=True)
class Chunk:
    doc: str  # path relative to the library root, with forward slashes
    start_line: int  # 1-based, inclusive
    end_line: int  # 1-based, inclusive
    text: str
    heading: str = ""  # Markdown heading path, e.g. "Falcon > Budget"
    page: int | None = None  # PDFs: line numbers are within this page; cite by page

    @property
    def cite(self) -> str:
        if self.page is not None:
            return f"{self.doc}:p{self.page}"
        if self.start_line == self.end_line:
            return f"{self.doc}:{self.start_line}"
        return f"{self.doc}:{self.start_line}-{self.end_line}"

    def for_embedding(self) -> str:
        """Text sent to the embedding model: document and section give context."""
        ctx = f"{self.doc}" + (f" > {self.heading}" if self.heading else "")
        if self.page is not None:
            ctx += f" (page {self.page})"
        return f"{ctx}\n{self.text}"


def _blocks(lines: list[str], find_heading) -> list[tuple[int, int, str]]:
    """Group lines into (start, end, heading_path) blocks split at blank lines and headings."""
    blocks: list[tuple[int, int, str]] = []
    stack: list[tuple[int, str]] = []  # (level, title)
    start: int | None = None
    current_heading = ""

    def close(end: int) -> None:
        nonlocal start
        if start is not None:
            blocks.append((start, end, current_heading))
            start = None

    for i, line in enumerate(lines, 1):
        h = find_heading(line)
        if h:
            close(i - 1)
            level, title = h
            while stack and stack[-1][0] >= level:
                stack.pop()
            stack.append((level, title))
            current_heading = " > ".join(t for _, t in stack)
            start = i  # the heading line belongs to its section's first block
        elif not line.strip():
            close(i - 1)
        elif start is None:
            start = i
    close(len(lines))
    return blocks


def chunk_document(doc: str, text: str, max_chars: int = 1200,
                   min_chars: int = 200) -> list[Chunk]:
    """Pack consecutive blocks into chunks of at most ~max_chars.

    Chunks never cross a section boundary, except that in code a chunk shorter than
    min_chars (such as a lone `class Foo:` line) merges into the next one.
    """
    is_code = doc.lower().endswith(".py")
    lines = text.splitlines()
    chunks: list[Chunk] = []
    cur: list[tuple[int, int]] = []
    cur_heading = ""
    cur_len = 0

    def emit() -> None:
        nonlocal cur, cur_len
        if cur:
            s, e = cur[0][0], cur[-1][1]
            body = "\n".join(lines[s - 1 : e]).strip()
            if body:
                chunks.append(Chunk(doc, s, e, body, cur_heading))
        cur, cur_len = [], 0

    for s, e, heading in _blocks(lines, _heading_finder(doc)):
        size = sum(len(x) + 1 for x in lines[s - 1 : e])
        if size > max_chars:  # one huge block (e.g. code or a long paragraph): split by lines
            emit()
            cur_heading = heading
            for ls in range(s, e + 1):
                n = len(lines[ls - 1]) + 1
                if cur and cur_len + n > max_chars:
                    emit()
                    cur_heading = heading
                cur.append((ls, ls))
                cur_len += n
            emit()
            continue
        tiny_code_head = is_code and cur_len < min_chars
        if cur and ((heading != cur_heading and not tiny_code_head)
                    or cur_len + size > max_chars):
            emit()
        if not cur or tiny_code_head:
            cur_heading = heading  # a merged chunk takes the more specific heading
        cur.append((s, e))
        cur_len += size
    emit()
    return chunks


def chunk_pdf(doc: str, pages, max_chars: int = 1200) -> list[Chunk]:
    """One or more chunks per PDF page. Chunks never span pages, so each cites one page."""
    out: list[Chunk] = []
    for page in pages:
        for c in chunk_document(f"{doc}#page", page.text, max_chars):
            out.append(Chunk(doc, c.start_line, c.end_line, c.text, "", page.number))
    return out
