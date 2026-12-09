"""Turn files into text. PDFs are read page by page so citations can name the page."""

from __future__ import annotations

import functools
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Page:
    number: int  # 1-based page number
    text: str


def is_pdf(path: str | Path) -> bool:
    return str(path).lower().endswith(".pdf")


@functools.lru_cache(maxsize=32)
def _pdf_pages(path: str, mtime_ns: int, size: int) -> tuple[Page, ...]:
    try:
        from pypdf import PdfReader
    except ImportError as e:  # optional dependency
        raise RuntimeError("PDF support needs pypdf: pip install 'citewise[pdf]'") from e
    reader = PdfReader(path)
    if reader.is_encrypted:
        try:
            reader.decrypt("")
        except Exception as e:
            raise RuntimeError(f"{Path(path).name} is password-protected") from e
    pages = []
    for i, page in enumerate(reader.pages, 1):
        text = page.extract_text() or ""
        # Normalise whitespace per line but keep line structure.
        lines = [" ".join(line.split()) for line in text.splitlines()]
        pages.append(Page(i, "\n".join(line for line in lines if line)))
    return tuple(pages)


def load_pdf_pages(path: str | Path) -> list[Page]:
    """Text of each page. Scanned (image-only) pages come back empty: there is no OCR."""
    p = Path(path)
    st = p.stat()
    return list(_pdf_pages(str(p.resolve()), st.st_mtime_ns, st.st_size))


def load_text(path: str | Path) -> str:
    return Path(path).read_text(encoding="utf-8-sig", errors="replace")
