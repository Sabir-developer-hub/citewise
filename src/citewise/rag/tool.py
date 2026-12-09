"""The `search_documents` tool the agent uses to find relevant passages."""

from __future__ import annotations

from citewise.rag.index import Index

MAX_TOP_K = 10


class SearchTool:
    def __init__(self, index: Index) -> None:
        self.index = index

    def search_documents(self, query: str, top_k: int = 5) -> str:
        """Search the document library for passages relevant to a query.

        Returns the best-matching passages with citation labels like [notes/a.md:12-30].
        Use specific keywords and names. Use read_document to see more around a passage.

        Args:
            query: What to look for, in natural language or keywords.
            top_k: Number of passages to return (1-10).
        """
        hits = self.index.search(query, k=max(1, min(top_k, MAX_TOP_K)))
        if not hits:
            return "No matching passages."
        out = []
        for h in hits:
            where = f" ({h.chunk.heading})" if h.chunk.heading else ""
            out.append(f"[{h.chunk.cite}]{where}\n{h.chunk.text}")
        return "\n\n---\n\n".join(out)
