"""Answer, check every citation, and let the agent repair what failed."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from citewise.agent import Agent, AgentResult
from citewise.citations import CitationReport, check_citations

REPAIR_MESSAGE = """\
Automatic citation check: {n} citation(s) in your answer could not be verified:
{problems}

Fix this now: open the sources you want to cite (fetch_url for web pages, read_document \
or search_documents for documents; search-result snippets do not count), correct the \
citations, or remove the claims you cannot support. Then reply with the complete revised \
answer, not just the changes."""


def repair_message(report: CitationReport) -> str:
    problems = "\n".join(f"- [{c.citation.raw}]: {c.status.replace('_', ' ')} ({c.detail})"
                         for c in report.failed + [c for c in report.checks
                                                   if c.status == "snippet_only"])
    n = len(report.failed) + report.counts["snippet_only"]
    return REPAIR_MESSAGE.format(n=n, problems=problems)


def needs_repair(report: CitationReport) -> bool:
    return bool(report.failed) or report.counts["snippet_only"] > 0


def answer_with_verification(
    agent: Agent,
    question: str,
    library_root: str | Path | None = None,
    max_repairs: int = 1,
    on_repair: Callable[[int, CitationReport], None] | None = None,
) -> tuple[AgentResult, CitationReport, int]:
    """Run the agent, then up to `max_repairs` rounds of citation repair.

    Returns (final result, final citation report, repair rounds used).
    """
    result = agent.run(question)
    report = check_citations(result.answer, result.tool_outputs, library_root)
    rounds = 0
    while rounds < max_repairs and result.status == "done" and needs_repair(report):
        rounds += 1
        if on_repair:
            on_repair(rounds, report)
        result = agent.follow_up(result, repair_message(report))
        report = check_citations(result.answer, result.tool_outputs, library_root)
    return result, report, rounds
