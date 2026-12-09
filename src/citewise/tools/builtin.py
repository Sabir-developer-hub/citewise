"""Built-in research tools: a local document library and a safe web page reader."""

from __future__ import annotations

import io
import ipaddress
import json
import re
import socket
import urllib.parse
import urllib.request
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlparse

from citewise.loaders import is_pdf, load_pdf_pages, load_text
from citewise.tools.registry import ToolError

TEXT_SUFFIXES = {
    ".txt", ".md", ".rst", ".csv", ".json", ".html", ".htm",
    ".py", ".js", ".ts", ".java", ".cpp", ".c", ".h", ".go", ".rs", ".toml", ".yml", ".yaml",
}
DOC_SUFFIXES = TEXT_SUFFIXES | {".pdf"}
MAX_FETCH_BYTES = 2_000_000
MAX_DOC_BYTES = 5_000_000
MAX_PDF_BYTES = 50_000_000
MAX_PDF_PAGES_PER_READ = 10


def iter_documents(root: Path) -> list[Path]:
    """Readable documents under root, skipping hidden folders (.git, .venv, the index...)."""
    out = []
    for p in root.rglob("*"):
        rel = p.relative_to(root)
        if any(part.startswith(".") or part in ("node_modules", "__pycache__")
               for part in rel.parts[:-1]):
            continue
        suffix = p.suffix.lower()
        if not p.is_file() or p.name.startswith(".") or suffix not in DOC_SUFFIXES:
            continue
        limit = MAX_PDF_BYTES if suffix == ".pdf" else MAX_DOC_BYTES
        if p.stat().st_size <= limit:
            out.append(p)
    return sorted(out)


class DocumentLibrary:
    """Read-only access to text files under one folder. Paths cannot escape it."""

    def __init__(self, root: str | Path) -> None:
        self.root = Path(root).resolve()
        if not self.root.is_dir():
            raise ValueError(f"document folder not found: {self.root}")

    def _resolve(self, rel: str) -> Path:
        p = (self.root / rel).resolve()
        if not p.is_relative_to(self.root):
            raise ToolError("Path is outside the document library.")
        if any(part.startswith(".") for part in p.relative_to(self.root).parts):
            raise ToolError("Hidden files and folders are not readable.")
        return p

    def list_documents(self) -> str:
        """List the documents available in the local library, with their sizes."""
        files = iter_documents(self.root)
        if not files:
            return "The library is empty."
        shown = files[:300]
        listing = "\n".join(f"{p.relative_to(self.root).as_posix()} ({p.stat().st_size} bytes)"
                            for p in shown)
        if len(files) > len(shown):
            listing += f"\n... and {len(files) - len(shown)} more. Use search_documents."
        return listing

    def read_document(self, path: str, start_line: int = 1, max_lines: int = 200) -> str:
        """Read part of a document from the local library. Lines are numbered for citation.

        For PDFs, start_line and max_lines count PAGES instead (up to 10 pages per call),
        and passages are cited by page, e.g. [report.pdf:p3].

        Args:
            path: Document path exactly as shown by list_documents.
            start_line: First line (or PDF page) to read, counting from 1.
            max_lines: Maximum number of lines to return (up to 500), or PDF pages (up to 10).
        """
        p = self._resolve(path)
        if not p.is_file() or p.suffix.lower() not in DOC_SUFFIXES:
            raise ToolError(f"No readable document at {path!r}. Use list_documents first.")
        if is_pdf(p):
            return self._read_pdf(path, p, start_line, max_lines)
        lines = load_text(p).splitlines()
        start = max(start_line, 1)
        chunk = lines[start - 1 : start - 1 + min(max(max_lines, 1), 500)]
        body = "\n".join(f"{start + i}: {line}" for i, line in enumerate(chunk))
        end = start + len(chunk) - 1
        return f"[{path}, lines {start}-{end} of {len(lines)}]\n{body}"

    @staticmethod
    def _read_pdf(path: str, p: Path, start_page: int, max_pages: int) -> str:
        try:
            pages = load_pdf_pages(p)
        except RuntimeError as e:
            raise ToolError(str(e)) from e
        if not pages:
            return f"[{path}, 0 pages]"
        start = min(max(start_page, 1), len(pages))
        chosen = pages[start - 1 : start - 1 + min(max(max_pages, 1), MAX_PDF_PAGES_PER_READ)]
        body = "\n\n".join(
            f"--- page {pg.number} (cite as [{path}:p{pg.number}]) ---\n"
            + (pg.text or "(no extractable text: scanned image?)")
            for pg in chosen
        )
        return f"[{path}, pages {chosen[0].number}-{chosen[-1].number} of {len(pages)}]\n{body}"

    def tools(self) -> list:
        return [self.list_documents, self.read_document]


class _TextExtractor(HTMLParser):
    SKIP = {"script", "style", "noscript", "svg", "head"}

    def __init__(self) -> None:
        super().__init__()
        self.parts: list[str] = []
        self._skip = 0

    def handle_starttag(self, tag, attrs):
        if tag in self.SKIP:
            self._skip += 1
        elif tag in ("p", "br", "div", "li", "h1", "h2", "h3", "h4", "tr"):
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag in self.SKIP and self._skip:
            self._skip -= 1

    def handle_data(self, data):
        if not self._skip and data.strip():
            self.parts.append(data.strip() + " ")


def html_to_text(html: str) -> str:
    parser = _TextExtractor()
    parser.feed(html)
    lines = (line.strip() for line in "".join(parser.parts).splitlines())
    return "\n".join(line for line in lines if line)


def _check_public_url(url: str) -> None:
    """Refuse non-http(s) URLs and hosts that resolve to private or local addresses (SSRF)."""
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        raise ToolError("Only http(s) URLs are allowed.")
    try:
        infos = socket.getaddrinfo(parsed.hostname, None)
    except socket.gaierror as e:
        raise ToolError(f"Could not resolve host {parsed.hostname!r}.") from e
    for info in infos:
        ip = ipaddress.ip_address(info[4][0])
        if not ip.is_global:
            raise ToolError("That URL points to a private or local address.")


USER_AGENT = "citewise/0.3 (open-source research agent)"


class _SafeRedirects(urllib.request.HTTPRedirectHandler):
    """Re-check every redirect hop, so a public URL cannot bounce to a private address."""

    max_redirections = 5

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        _check_public_url(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


_opener = urllib.request.build_opener(_SafeRedirects)
_WIKI = re.compile(r"^https?://(?P<lang>[a-z\-]+)\.(?:m\.)?wikipedia\.org/wiki/(?P<title>[^?#]+)")


def _wikipedia_text(lang: str, title: str) -> str | None:
    """Plain-text article via the MediaWiki API: cleaner than scraping the HTML page."""
    params = urllib.parse.urlencode({
        "action": "query", "prop": "extracts", "explaintext": 1, "redirects": 1,
        "titles": urllib.parse.unquote(title).replace("_", " "), "format": "json",
    })
    req = urllib.request.Request(f"https://{lang}.wikipedia.org/w/api.php?{params}",
                                 headers={"User-Agent": USER_AGENT})
    with _opener.open(req, timeout=15) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    for page in data.get("query", {}).get("pages", {}).values():
        if page.get("extract"):
            return f"# {page['title']}\n{page['extract']}"
    return None


def fetch_url(url: str) -> str:
    """Fetch a public web page (or PDF) and return its readable text.

    Args:
        url: Full http(s) URL of the page.
    """
    _check_public_url(url)
    wiki = _WIKI.match(url)
    if wiki:
        try:
            text = _wikipedia_text(wiki["lang"], wiki["title"])
            if text:
                return f"[{url}]\n{text}"
        except Exception:
            pass  # fall back to fetching the page itself
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with _opener.open(req, timeout=15) as resp:
        ctype = resp.headers.get("Content-Type", "")
        raw = resp.read(MAX_FETCH_BYTES)
    if "application/pdf" in ctype or raw[:5] == b"%PDF-":
        return f"[{url}]\n{_pdf_bytes_to_text(raw)}"
    charset = "utf-8"
    if "charset=" in ctype:
        charset = ctype.split("charset=")[-1].split(";")[0].strip() or "utf-8"
    body = raw.decode(charset, errors="replace")
    text = html_to_text(body) if "html" in ctype or "<html" in body[:500].lower() else body
    return f"[{url}]\n{text}"


def _pdf_bytes_to_text(raw: bytes) -> str:
    try:
        from pypdf import PdfReader
    except ImportError as e:
        raise ToolError("This URL is a PDF; PDF support needs pypdf installed.") from e
    try:
        reader = PdfReader(io.BytesIO(raw))
        return "\n\n".join(f"--- page {i} ---\n{p.extract_text() or ''}"
                           for i, p in enumerate(reader.pages, 1))
    except Exception as e:
        raise ToolError(f"Could not read the PDF: {e}") from e
