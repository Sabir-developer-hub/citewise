"""Web search backends behind one `web_search` tool.

- wikipedia: no key needed; good for background and definitions.
- tavily: general web search; needs TAVILY_API_KEY (free tier available at tavily.com).
"""

from __future__ import annotations

import json
import os
import re
import urllib.parse
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass
from html import unescape
from typing import Protocol

from citewise.tools.registry import ToolError

USER_AGENT = "citewise/0.3 (open-source research agent)"
MAX_RESULTS = 8


@dataclass(frozen=True)
class SearchResult:
    title: str
    url: str
    snippet: str


class SearchBackend(Protocol):
    name: str

    def search(self, query: str, max_results: int) -> list[SearchResult]: ...


def _http_json(url: str, data: dict | None = None, headers: dict | None = None,
               timeout: float = 20) -> dict:
    body = json.dumps(data).encode() if data is not None else None
    req = urllib.request.Request(url, data=body, headers={
        "User-Agent": USER_AGENT,
        **({"Content-Type": "application/json"} if body else {}),
        **(headers or {}),
    })
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _strip_tags(html: str) -> str:
    return unescape(re.sub(r"<[^>]+>", "", html))


class WikipediaSearch:
    name = "wikipedia"

    def __init__(self, lang: str = "en", http=_http_json) -> None:
        self.lang, self.http = lang, http

    def search(self, query: str, max_results: int) -> list[SearchResult]:
        params = urllib.parse.urlencode({
            "action": "query", "list": "search", "srsearch": query, "srlimit": max_results,
            "format": "json", "utf8": 1,
        })
        data = self.http(f"https://{self.lang}.wikipedia.org/w/api.php?{params}")
        out = []
        for item in data.get("query", {}).get("search", []):
            title = item["title"]
            url = f"https://{self.lang}.wikipedia.org/wiki/" + urllib.parse.quote(
                title.replace(" ", "_"))
            out.append(SearchResult(title, url, _strip_tags(item.get("snippet", ""))))
        return out


class TavilySearch:
    name = "tavily"

    def __init__(self, api_key: str | None = None, http=_http_json) -> None:
        self.api_key = api_key or os.environ.get("TAVILY_API_KEY", "")
        if not self.api_key:
            raise ValueError("TavilySearch needs TAVILY_API_KEY")
        self.http = http

    def search(self, query: str, max_results: int) -> list[SearchResult]:
        data = self.http(
            "https://api.tavily.com/search",
            # Key sent both ways: the Bearer header (current API) and in the body (older API).
            data={"query": query, "max_results": max_results, "search_depth": "basic",
                  "api_key": self.api_key},
            headers={"Authorization": f"Bearer {self.api_key}"},
        )
        return [SearchResult(r.get("title", ""), r["url"], r.get("content", "")[:500])
                for r in data.get("results", []) if r.get("url")]


def default_backend() -> SearchBackend:
    return TavilySearch() if os.environ.get("TAVILY_API_KEY") else WikipediaSearch()


def make_web_search(backend: SearchBackend) -> Callable[..., str]:
    def web_search(query: str, max_results: int = 5) -> str:
        """Search the web and return result titles, URLs and short snippets.

        Snippets are not reliable sources: fetch_url a result before citing it.

        Args:
            query: Search query.
            max_results: Number of results (1-8).
        """
        try:
            results = backend.search(query, max(1, min(max_results, MAX_RESULTS)))
        except Exception as e:
            raise ToolError(f"{backend.name} search failed: {type(e).__name__}: {e}") from e
        if not results:
            return f"No results from {backend.name} for {query!r}."
        lines = [f"Results from {backend.name}:"]
        for r in results:
            lines.append(f"[{r.url}] {r.title}\n    {r.snippet}")
        return "\n".join(lines)

    if backend.name == "wikipedia":
        # The model writes better queries when it knows what it is searching.
        web_search.__doc__ = web_search.__doc__.replace(
            "Search the web and return result titles, URLs and short snippets.",
            "Search Wikipedia (the only web search available) and return article titles, "
            "URLs and short snippets.\n\nUse short topic keywords like an article title "
            "(e.g. 'retrieval-augmented generation'), not full questions.",
        )
    return web_search
