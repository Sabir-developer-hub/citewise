import numpy as np
import pytest

from citewise.agent import Agent
from citewise.providers.fake import FakeProvider, turn
from citewise.rag import HashEmbedder, Index, SearchTool, chunk_document
from citewise.rag.bm25 import BM25, tokenize
from citewise.tools import DocumentLibrary, ToolError, ToolRegistry
from citewise.types import ToolCall

DOC = """# Falcon

Intro paragraph.

## Budget
Approved: USD 120,000.
Spent: USD 86,500.

## Risks
1. Payment integration.
2. Bus factor of one.
"""


def test_chunks_follow_sections_and_keep_line_numbers():
    chunks = chunk_document("f.md", DOC)
    assert [(c.start_line, c.end_line, c.heading) for c in chunks] == [
        (1, 3, "Falcon"),
        (5, 7, "Falcon > Budget"),
        (9, 11, "Falcon > Risks"),
    ]
    lines = DOC.splitlines()
    for c in chunks:  # chunk text is exactly the cited lines
        assert c.text == "\n".join(lines[c.start_line - 1 : c.end_line]).strip()
    assert chunks[1].cite == "f.md:5-7"


PY = '''import os

# A comment, not a heading.
X = 1


class Store:
    """Keeps things."""

    def get(self, key):
        return key


def helper():
    return 2
'''


def test_python_chunks_split_at_defs_and_comments_are_not_headings():
    chunks = chunk_document("pkg/store.py", PY, max_chars=60, min_chars=0)
    heads = [c.heading for c in chunks]
    assert heads == ["", "Store", "Store > get", "helper"]
    assert chunks[2].text.startswith("def get") and chunks[2].cite == "pkg/store.py:10-11"
    txt = chunk_document("notes.txt", "# not a heading\n\ntext\n")
    assert all(c.heading == "" for c in txt)


def test_tiny_code_chunks_merge_into_the_next_section():
    code = "class A:\n    def f(self):\n        return 1\n\n\ndef g():\n    return 2\n"
    chunks = chunk_document("a.py", code, min_chars=200)
    assert len(chunks) == 1 and chunks[0].heading == "g"
    assert chunks[0].start_line == 1 and chunks[0].end_line == 7


def test_rate_limiter_waits_for_the_window():
    from citewise.rag.embeddings import RateLimiter

    now = [0.0]
    slept = []

    def sleep(s):
        slept.append(s)
        now[0] += s

    rl = RateLimiter(100, window=60, clock=lambda: now[0], sleep=sleep)
    rl.acquire(60)
    rl.acquire(40)
    assert slept == []
    rl.acquire(10)  # over the limit: must wait for the first batch to leave the window
    assert slept and now[0] >= 60


def test_long_block_is_split_by_lines():
    text = "\n".join(f"line {i} " + "x" * 50 for i in range(1, 41))
    chunks = chunk_document("big.txt", text, max_chars=300)
    assert len(chunks) > 1
    assert all(len(c.text) <= 300 for c in chunks)
    covered = [n for c in chunks for n in range(c.start_line, c.end_line + 1)]
    assert covered == list(range(1, 41))  # every line exactly once, in order


def test_bm25_prefers_rare_matching_terms():
    bm = BM25(["the cat sat", "budget approved USD 120,000", "the cat and the dog"])
    s = bm.scores("approved budget")
    assert s[1] > 0 and s[0] == 0 and s[2] == 0
    assert tokenize("USD 120,000 v1.2 e-mail") == ["usd", "120", "000", "v1.2", "e-mail"]


@pytest.fixture
def library(tmp_path):
    (tmp_path / "falcon.md").write_text(DOC, encoding="utf-8")
    (tmp_path / "pets.md").write_text("# Pets\n\nCats sleep a lot.\n\nDogs bark.\n",
                                      encoding="utf-8")
    (tmp_path / ".hidden").mkdir()
    (tmp_path / ".hidden" / "secret.md").write_text("budget secret", encoding="utf-8")
    return tmp_path


class CountingEmbedder(HashEmbedder):
    def __init__(self):
        super().__init__(64)
        self.embedded = 0

    def embed(self, texts, kind):
        if kind == "document":
            self.embedded += len(texts)
        return super().embed(texts, kind)


def test_index_build_search_and_incremental_update(library):
    emb = CountingEmbedder()
    index, stats = Index.build(library, emb)
    assert (stats.files, stats.reused_files) == (2, 0)
    assert all(not c.doc.startswith(".") for c in index.chunks)  # hidden folder skipped
    assert index.vectors.shape == (len(index.chunks), 64)
    assert np.allclose(np.linalg.norm(index.vectors, axis=1), 1.0)

    hits = index.search("approved budget", k=2, mode="hybrid")
    assert hits[0].chunk.cite == "falcon.md:5-7"
    assert hits[0].keyword_rank == 1 and hits[0].vector_rank is not None

    # Nothing changed: no re-embedding.
    emb.embedded = 0
    _, stats = Index.build(library, emb)
    assert stats.reused_files == 2 and emb.embedded == 0
    assert not Index.load(library, emb).is_stale()

    # One file changed, one removed: only the changed file is embedded again.
    (library / "pets.md").write_text("# Pets\n\nParrots talk.\n", encoding="utf-8")
    (library / "falcon.md").unlink()
    assert Index.load(library, emb).is_stale()
    index, stats = Index.build(library, emb)
    assert (stats.files, stats.reused_files, stats.removed_files) == (1, 0, 1)
    assert emb.embedded == len(index.chunks)
    assert index.search("parrots")[0].chunk.doc == "pets.md"


def test_load_round_trip_and_keyword_only(library):
    Index.build(library, None)
    loaded = Index.load(library)
    assert loaded.embedder is None and loaded.vectors is None
    assert loaded.search("dogs", mode="keyword")[0].chunk.doc == "pets.md"
    with pytest.raises(ValueError):
        loaded.search("dogs", mode="vector")


def test_changing_embedder_rebuilds(library):
    Index.build(library, HashEmbedder(32))
    index, stats = Index.build(library, HashEmbedder(64))
    assert stats.reused_files == 0 and index.vectors.shape[1] == 64


def test_search_tool_and_agent_integration(library):
    index, _ = Index.build(library, HashEmbedder(64))
    tool = SearchTool(index)
    out = tool.search_documents("payment integration risk", top_k=1)
    assert out.startswith("[falcon.md:9-11] (Falcon > Risks)")

    reg = ToolRegistry([tool.search_documents])
    p = FakeProvider([
        turn(tool_calls=[ToolCall("c1", "search_documents", {"query": "budget", "top_k": 2})]),
        turn("USD 120,000 [falcon.md:5-7]"),
    ])
    r = Agent(p, reg).run("budget?")
    assert "falcon.md:5-7" in p.received[1]["tool_results"][0].content
    assert r.answer.endswith("[falcon.md:5-7]")


def test_library_hides_index_and_hidden_files(library):
    Index.build(library, None)
    lib = DocumentLibrary(library)
    assert ".citewise" not in lib.list_documents() and "secret" not in lib.list_documents()
    with pytest.raises(ToolError):
        lib.read_document(".citewise/manifest.json")
    with pytest.raises(ToolError):
        lib.read_document(".hidden/secret.md")
