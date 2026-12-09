from typing import Literal

import pytest

from citewise.tools import DocumentLibrary, ToolError, ToolRegistry, tool_from_function
from citewise.tools.builtin import _check_public_url, html_to_text
from citewise.types import ToolCall


def search(query: str, limit: int = 5, mode: Literal["fast", "deep"] = "fast",
           tags: list[str] | None = None) -> str:
    """Search things.

    Args:
        query: What to look for.
        limit: Max results.
    """
    return query


def test_schema_from_signature_and_docstring():
    spec = tool_from_function(search).spec
    assert spec.description == "Search things."
    p = spec.parameters
    assert p["required"] == ["query"]
    assert p["additionalProperties"] is False
    assert p["properties"]["query"] == {"type": "string", "description": "What to look for."}
    assert p["properties"]["limit"]["type"] == "integer"
    assert p["properties"]["mode"]["enum"] == ["fast", "deep"]
    assert p["properties"]["tags"] == {"type": "array", "items": {"type": "string"}}


def test_tool_needs_docstring():
    def nodoc(x: str) -> str:
        return x

    with pytest.raises(ValueError):
        tool_from_function(nodoc)


def test_validation():
    reg = ToolRegistry([search])
    assert reg.execute(ToolCall("1", "search", {})).is_error
    assert reg.execute(ToolCall("2", "search", {"query": "a", "x": 1})).is_error
    assert reg.execute(ToolCall("3", "search", {"query": "a", "mode": "slow"})).is_error
    assert reg.execute(ToolCall("4", "search", {"query": "a", "limit": True})).is_error
    assert reg.execute(ToolCall("5", "search", {"query": "a"})).content == "a"


@pytest.fixture
def lib(tmp_path):
    (tmp_path / "notes").mkdir()
    (tmp_path / "notes" / "a.md").write_text("\n".join(f"line {i}" for i in range(1, 11)))
    (tmp_path / "skip.bin").write_bytes(b"\x00")
    return DocumentLibrary(tmp_path)


def test_library_lists_and_reads_with_line_numbers(lib):
    listing = lib.list_documents().splitlines()
    assert len(listing) == 1 and listing[0].startswith("notes/a.md (")
    out = lib.read_document("notes/a.md", start_line=3, max_lines=2)
    assert out.splitlines() == ["[notes/a.md, lines 3-4 of 10]", "3: line 3", "4: line 4"]


def test_library_blocks_path_escape(lib):
    with pytest.raises(ToolError):
        lib.read_document("../../etc/passwd")
    with pytest.raises(ToolError):
        lib.read_document("skip.bin")


def test_library_methods_register_as_tools(lib):
    reg = ToolRegistry(lib.tools())
    names = [s.name for s in reg.specs]
    assert names == ["list_documents", "read_document"]
    assert reg.specs[1].parameters["required"] == ["path"]


@pytest.mark.parametrize("url", [
    "file:///etc/passwd", "ftp://example.com", "http://127.0.0.1/", "http://localhost:8080/",
    "http://10.0.0.5/", "http://169.254.169.254/latest/meta-data",
])
def test_fetch_blocks_unsafe_urls(url):
    with pytest.raises(ToolError):
        _check_public_url(url)


def test_html_to_text_drops_scripts():
    html = "<html><head><title>t</title></head><body><script>x()</script><p>Hello</p>" \
           "<p>world</p></body></html>"
    assert html_to_text(html) == "Hello\nworld"
