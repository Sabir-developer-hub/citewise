"""Milestone 6: the local web UI."""

import json

import pytest

pytest.importorskip("fastapi")
pytest.importorskip("httpx")
from fastapi.testclient import TestClient  # noqa: E402

from citewise.providers.fake import FakeProvider, turn  # noqa: E402
from citewise.tools import DocumentLibrary, ToolRegistry  # noqa: E402
from citewise.types import ToolCall  # noqa: E402
from citewise.web import app as webapp  # noqa: E402


def events(body: str) -> list[tuple[str, dict]]:
    out = []
    for block in body.strip().split("\n\n"):
        kind = block.split("\n")[0].removeprefix("event: ")
        out.append((kind, json.loads(block.split("data: ", 1)[1])))
    return out


@pytest.fixture
def lib(tmp_path):
    (tmp_path / "policy.md").write_text("# Leave\n\nAnnual leave is 25 days.\n", encoding="utf-8")
    return tmp_path


def client_for(lib, turns, monkeypatch, judge=None):
    provider = FakeProvider(turns)
    monkeypatch.setattr(webapp, "get_provider", lambda name, **kw: provider)
    app = webapp.create_app(provider="fake", docs=str(lib),
                            build_registry=lambda web: ToolRegistry(DocumentLibrary(lib).tools()),
                            make_judge=judge)
    return TestClient(app)


def test_page_and_config(lib, monkeypatch):
    c = client_for(lib, [], monkeypatch)
    assert "<title>citewise</title>" in c.get("/").text
    assert c.get("/api/config").json() == {"provider": "fake", "model": "default",
                                           "docs": lib.name}


def test_ask_streams_steps_then_checked_answer(lib, monkeypatch):
    c = client_for(lib, [
        turn(tool_calls=[ToolCall("r", "read_document", {"path": "policy.md"})]),
        turn("Leave is 25 days [policy.md:3]. Also [policy.md:9]."),
        turn("Leave is 25 days [policy.md:3]. Also [policy.md:9]."),  # repair didn't fix it
    ], monkeypatch)
    r = c.post("/api/ask", json={"question": "How much leave?"})
    assert r.headers["content-type"].startswith("text/event-stream")
    evs = events(r.text)
    assert evs[0] == ("step", {"tool": "read_document", "args": {"path": "policy.md"}})
    assert evs[1] == ("repair", {"summary": "citations: 1/2 verified, 1 bad range"})
    kind, done = evs[-1]
    assert kind == "done" and done["status"] == "done"
    by_cite = {s["cite"]: s for s in done["sources"]}
    assert by_cite["policy.md:3"]["status"] == "ok"
    assert by_cite["policy.md:3"]["excerpt"] == "Annual leave is 25 days."
    assert by_cite["policy.md:9"]["status"] == "bad_range"
    assert done["repairs"] == 1 and done["stats"]["calls"] == 3 and done["stats"]["cost"] == 0.0


def test_errors_become_an_error_event(lib, monkeypatch):
    c = client_for(lib, [], monkeypatch)  # provider has no turns: raises
    kind, data = events(c.post("/api/ask", json={"question": "q"}).text)[-1]
    assert kind == "error" and "ran out of scripted turns" in data["message"]


def test_question_is_validated(lib, monkeypatch):
    c = client_for(lib, [], monkeypatch)
    assert c.post("/api/ask", json={"question": ""}).status_code == 422
    assert c.post("/api/ask", json={"question": "x" * 2001}).status_code == 422
