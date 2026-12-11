"""Milestone 3: PDFs, web search, safe redirects, citation checking, reports."""

import pytest

from citewise.agent import Agent
from citewise.citations import check_citations, collect_evidence, parse_citations
from citewise.providers.fake import FakeProvider, turn
from citewise.rag import HashEmbedder, Index, SearchTool
from citewise.report import render_report
from citewise.testing import make_pdf
from citewise.tools import (
    DocumentLibrary,
    TavilySearch,
    ToolError,
    ToolRegistry,
    WikipediaSearch,
    make_web_search,
)
from citewise.tools.builtin import _SafeRedirects
from citewise.types import ToolCall

PAGES = [
    "Board update Q3 2026\nRevenue grew 41 percent year over year.",
    "Hiring\nWe hired 12 engineers in Q3.\nAttrition was 4 percent.",
]


@pytest.fixture
def lib(tmp_path):
    (tmp_path / "board.pdf").write_bytes(make_pdf(PAGES))
    (tmp_path / "notes.md").write_text("# Notes\n\nline two\nline three\n", encoding="utf-8")
    return tmp_path


# ---------- PDFs ----------

def test_pdf_pages_are_read_and_cited_by_page(lib):
    out = DocumentLibrary(lib).read_document("board.pdf", start_line=2, max_lines=5)
    assert out.splitlines()[0] == "[board.pdf, pages 2-2 of 2]"
    assert "We hired 12 engineers" in out and "[board.pdf:p2]" in out


def test_pdf_is_indexed_with_page_citations(lib):
    index, stats = Index.build(lib, HashEmbedder(64))
    pdf_chunks = [c for c in index.chunks if c.doc == "board.pdf"]
    assert [c.page for c in pdf_chunks] == [1, 2]
    assert pdf_chunks[1].cite == "board.pdf:p2"
    hit = SearchTool(index).search_documents("engineers hired", top_k=1)
    assert hit.startswith("[board.pdf:p2]")


def test_broken_pdf_is_skipped_not_fatal(lib):
    (lib / "broken.pdf").write_bytes(b"%PDF-1.4 not really")
    msgs = []
    index, _ = Index.build(lib, None, progress=msgs.append)
    assert any("broken.pdf" in m for m in msgs)
    assert not index.is_stale()  # skipped file is remembered, not retried every run


# ---------- citation parsing and checking ----------

def test_parse_citations_formats():
    text = ("A [notes.md:2-3]. B [board.pdf:p2; notes.md:4]. C [https://ex.org/a/]. "
            "Not citations: [x] [see above] [link](https://ex.org). Dup [notes.md:2-3].")
    cites = parse_citations(text)
    assert [c.raw for c in cites] == ["notes.md:2-3", "board.pdf:p2", "notes.md:4",
                                      "https://ex.org/a/"]
    assert cites[1].page == 2 and (cites[2].start, cites[2].end) == (4, 4)
    assert cites[3].target == "https://ex.org/a"


def test_evidence_from_tool_outputs():
    ev = collect_evidence([
        "[notes.md, lines 1-3 of 4]\n1: # Notes",
        "[board.pdf:p2]\nWe hired...\n\n---\n\n[notes.md:4] (Notes)\nline three",
        "[board.pdf, pages 1-1 of 2]\n--- page 1 ---",
        "[https://ex.org/a]\npage text",
        "Results from wikipedia:\n[https://en.wikipedia.org/wiki/X] X\n    snippet",
    ])
    assert ev.lines == {"notes.md": [(1, 3), (4, 4)]}
    assert ev.pages == {"board.pdf": {1, 2}}
    assert ev.fetched == {"https://ex.org/a"}
    assert ev.snippets == {"https://en.wikipedia.org/wiki/X"}


def test_check_citations_statuses(lib):
    outputs = [
        "[notes.md, lines 1-2 of 4]\n...",
        "[board.pdf, pages 1-1 of 2]\n...",
        "[https://ex.org/read]\n...",
        "Results from wikipedia:\n[https://ex.org/snip] t\n    s",
    ]
    answer = ("[notes.md:2] [notes.md:4] [notes.md:9] [gone.md:1] [board.pdf:p1] "
              "[board.pdf:p2] [board.pdf:p7] [https://ex.org/read] [https://ex.org/snip] "
              "[https://ex.org/never]")
    report = check_citations(answer, outputs, lib)
    statuses = {c.citation.raw: c.status for c in report.checks}
    assert statuses == {
        "notes.md:2": "ok",
        "notes.md:4": "not_read",
        "notes.md:9": "bad_range",
        "gone.md:1": "missing",
        "board.pdf:p1": "ok",
        "board.pdf:p2": "not_read",
        "board.pdf:p7": "bad_range",
        "https://ex.org/read": "ok",
        "https://ex.org/snip": "snippet_only",
        "https://ex.org/never": "not_fetched",
    }
    assert not report.ok
    assert report.summary().startswith("citations: 3/10 verified")


def test_path_escape_in_citation_is_missing(lib):
    report = check_citations("[../secret.md:1]", [], lib)
    assert report.checks[0].status == "missing"


# ---------- web search ----------

def test_wikipedia_backend_parses_results():
    def http(url, data=None, headers=None):
        assert "srsearch=solar+power" in url
        return {"query": {"search": [
            {"title": "Solar power", "snippet": "<span>Solar</span> power is &amp; more"}]}}

    res = WikipediaSearch(http=http).search("solar power", 3)
    assert res[0].url == "https://en.wikipedia.org/wiki/Solar_power"
    assert res[0].snippet == "Solar power is & more"


def test_tavily_backend_sends_key_and_parses():
    seen = {}

    def http(url, data=None, headers=None):
        seen.update(url=url, data=data, headers=headers)
        return {"results": [{"title": "T", "url": "https://a.org", "content": "c"}]}

    res = TavilySearch(api_key="k", http=http).search("q", 2)
    assert seen["headers"]["Authorization"] == "Bearer k" and seen["data"]["max_results"] == 2
    assert res[0].url == "https://a.org"


def test_web_search_tool_output_and_errors():
    class Backend:
        name = "stub"

        def search(self, q, n):
            if q == "boom":
                raise OSError("network down")
            return []

    tool = make_web_search(Backend())
    assert "No results" in tool("x")
    with pytest.raises(ToolError, match="network down"):
        tool("boom")


def test_redirect_to_private_address_is_blocked():
    with pytest.raises(ToolError):
        _SafeRedirects().redirect_request(None, None, 302, "Found", {},
                                          "http://169.254.169.254/latest/meta-data")


# ---------- end to end: agent + citations + report ----------

def test_agent_run_citations_and_report(lib):
    index, _ = Index.build(lib, HashEmbedder(64))
    library = DocumentLibrary(lib)
    reg = ToolRegistry([SearchTool(index).search_documents, *library.tools()])
    provider = FakeProvider([
        turn(tool_calls=[ToolCall("c1", "search_documents",
                                  {"query": "engineers hired", "top_k": 1})]),
        turn("# Q3\n\n12 engineers were hired [board.pdf:p2]. Revenue grew 41% "
             "[board.pdf:p1]."),
    ])
    result = Agent(provider, reg).run("hiring?")
    cites = check_citations(result.answer, result.tool_outputs, lib)
    assert {c.citation.raw: c.status for c in cites.checks} == {
        "board.pdf:p2": "ok",  # returned by search
        "board.pdf:p1": "not_read",  # never seen in this run: flagged
    }
    md = render_report("hiring?", result, cites, "fake", lib)
    assert "## Sources" in md and "✅ `board.pdf:p2`" in md and "❌ `board.pdf:p1`" in md
    assert "> Hiring We hired 12 engineers in Q3." in md  # excerpt of the cited page
    assert "citations: 1/2 verified, 1 not read" in md


# ---------- self-repair of failed citations ----------

def _fetch_stub(url: str) -> str:
    """Fetch a page.

    Args:
        url: URL.
    """
    return f"[{url}]\npage text"


def test_repair_round_fixes_snippet_citation():
    from citewise.verify import answer_with_verification

    snippet_out = "Results from stub:\n[https://ex.org/a] A\n    snippet"
    calls = []

    def web_search(query: str) -> str:
        """Search.

        Args:
            query: q.
        """
        calls.append(query)
        return snippet_out

    reg = ToolRegistry([web_search, _fetch_stub])
    provider = FakeProvider([
        turn(tool_calls=[ToolCall("s1", "web_search", {"query": "x"})]),
        turn("Fact [https://ex.org/a]."),  # cites a snippet: should trigger repair
        turn(tool_calls=[ToolCall("f1", "_fetch_stub", {"url": "https://ex.org/a"})]),
        turn("Fact, now read [https://ex.org/a]."),
    ])
    repairs = []
    result, report, rounds = answer_with_verification(
        Agent(provider, reg), "q", on_repair=lambda n, r: repairs.append(r.summary()))
    assert rounds == 1 and repairs == ["citations: 0/1 verified, 1 snippet only"]
    repair_prompt = provider.received[2]["user_text"]
    assert "[https://ex.org/a]: snippet only" in repair_prompt
    assert report.ok and result.answer == "Fact, now read [https://ex.org/a]."
    assert len(result.steps) == 4  # earlier steps are kept, so evidence accumulates


def test_no_repair_when_citations_pass_or_disabled():
    from citewise.verify import answer_with_verification

    reg = ToolRegistry([_fetch_stub])
    script = [
        turn(tool_calls=[ToolCall("f1", "_fetch_stub", {"url": "https://ex.org/a"})]),
        turn("Fact [https://ex.org/a]."),
    ]
    _, report, rounds = answer_with_verification(Agent(FakeProvider(list(script)), reg), "q")
    assert rounds == 0 and report.ok

    bad = [turn("Fact [https://ex.org/never].")]
    _, report, rounds = answer_with_verification(Agent(FakeProvider(bad), reg), "q",
                                                 max_repairs=0)
    assert rounds == 0 and not report.ok


def test_follow_up_requires_finished_run():
    looping = [turn(tool_calls=[ToolCall("c", "_fetch_stub", {"url": "https://e.org"})])] * 3
    agent = Agent(FakeProvider(looping), ToolRegistry([_fetch_stub]), max_steps=1)
    r = agent.run("q")
    assert r.status == "max_steps"
    with pytest.raises(ValueError):
        agent.follow_up(r, "more")


def test_wikipedia_tool_description_guides_queries():
    from citewise.tools.registry import tool_from_function

    spec = tool_from_function(make_web_search(WikipediaSearch(http=lambda *a, **k: {}))).spec
    assert spec.description.startswith("Search Wikipedia")
    assert "short topic keywords" in spec.description


def test_parse_shorthand_multi_citations():
    cites = parse_citations("A [pm.md:3, 13-18]. B [r.pdf:p2; p5]. C [x] [9, 10].")
    assert [c.raw for c in cites] == ["pm.md:3", "pm.md:13-18", "r.pdf:p2", "r.pdf:p5"]
    assert (cites[1].start, cites[1].end) == (13, 18) and cites[3].page == 5
