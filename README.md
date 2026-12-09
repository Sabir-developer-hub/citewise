# citewise

A research agent that answers questions from your documents and the web, **cites every claim** down to the exact lines, and reports what each answer cost.

> Status: early development (milestone 3 of 7). See the roadmap below.
> Example outputs: [board briefing from documents + PDF](examples/reports/board-briefing.md) · [web research report](examples/reports/rag-explainer.md)

## Why

Most "chat with your docs" demos stop at a happy-path screenshot. citewise is built like production software:

- **Its own agent loop**, not a framework: tool calls, parallel execution, step limits, error recovery.
- **Provider-agnostic**: the loop talks to a small `Provider` interface. Gemini and Claude are supported; OpenAI and local models are planned.
- **Citations that are checked, then repaired**: every citation is verified against what the agent actually read in the run. Failures (a source never opened, a line range that does not exist, a search snippet cited as if it were the page) are sent back to the agent, which must read the source or drop the claim.
- **Retrieval that is measured, not assumed**: a labelled test set decides the search defaults (see [Retrieval results](#retrieval-results)).
- **Cost and latency tracking** on every run: tokens, prompt-cache hits, dollars and seconds.
- **Safe tools**: document access is sandboxed to one folder (hidden files excluded), and the web reader blocks private and local addresses (SSRF protection). Tool output is treated as data, not instructions.
- **Tested offline**: a scripted fake provider and a hashing embedder let everything run in CI without an API key.

## Quick start

```bash
python -m venv .venv
.venv\Scripts\activate          # Windows  (source .venv/bin/activate on macOS/Linux)
pip install -e ".[dev]"

copy .env.example .env          # then add GEMINI_API_KEY (free tier) or ANTHROPIC_API_KEY

citewise index examples/handbook                      # chunk + embed the documents
citewise ask "Our dashboards went down in March. What caused it and what are we doing about it?" --docs examples/handbook --no-web
```

Real output (Gemini 3.1 Flash-Lite, free tier):

```
  -> search_documents(query='dashboards down March')
  -> search_documents(query='prevention steps dashboard outage March')
The outage was caused by a schema migration that added an index to the events table
without the CONCURRENTLY option [postmortem-2026-03-14.md:7-8]. ... The incident lasted
95 minutes, from 09:12 to 10:47 UTC [postmortem-2026-03-14.md:3-5]. ...
[done | 3 model calls | 2 tool calls | 3,204 in / 451 out tokens | 11.3s]
```

| Provider | Flag | Key | Default model |
|---|---|---|---|
| Google Gemini | `--provider gemini` | `GEMINI_API_KEY` | `gemini-3.1-flash-lite` (free tier) |
| Anthropic Claude | `--provider claude` | `ANTHROPIC_API_KEY` | `claude-opus-5-5` |

Set `CITEWISE_PROVIDER` in `.env` to change the default.

## Commands

| Command | What it does |
|---|---|
| `citewise index <folder>` | Chunk and embed every document (Markdown, text, code, PDF). Re-running only re-embeds changed files. Use `--embedder none` for keyword search without an API. |
| `citewise search "<query>" --docs <folder>` | Show the top passages with citations. No LLM involved: fast and free. |
| `citewise ask "<question>" [--docs <folder>]` | The agent: searches documents and/or the web, reads, answers with checked citations. Updates a stale index automatically. `--no-web` keeps it offline, `-v` shows tool results, `--strict` exits non-zero if a citation fails. |
| `citewise report "<question>" [--docs <folder>] --out report.md` | Same agent, written up as a Markdown report with an executive summary, a source list with quoted excerpts, and the verification results. |
| `citewise eval-retrieval --docs <folder> --cases <file.jsonl>` | Score search quality (recall@k, MRR) on a labelled test set and compare modes. |

## How it works

```
question ─► Agent loop ─► Provider (Gemini, Claude, ...) ─► model turn
               ▲                                              │
               │              tool calls (parallel)           ▼
               └── ToolRegistry ◄── search_documents / read_document / web_search / fetch_url
                                            │
                               Index (.citewise/ next to your docs)
                     chunks.jsonl + vectors.npy + manifest (file hashes)

answer ─► citation check (against the run's tool outputs) ─► failures? ─► repair turn ─► report
```

- `citations.py`: parses `[file.md:12-18]`, `[report.pdf:p3]` and `[https://...]` citations and checks each one: does the source exist, is the range inside it, and did a tool return that passage during the run.
- `verify.py`: sends failed citations back to the agent in the same conversation for one repair round (configurable with `--repairs`).
- `tools/websearch.py`: `web_search` with a Wikipedia backend (no key) or Tavily (`TAVILY_API_KEY`). `fetch_url` re-checks every redirect hop against private addresses, reads Wikipedia as clean article text, and reads linked PDFs.
- `rag/chunker.py`: splits Markdown at headings and Python at `class`/`def`, and PDFs by page, keeping exact line ranges so every passage can be cited as `file:start-end` or `file.pdf:pN`.
- `rag/index.py`: persistent index with incremental updates (SHA-256 per file), vector search, BM25 keyword search and weighted reciprocal-rank fusion.
- `rag/embeddings.py`: Gemini embeddings with a sliding-window rate limiter for the free tier; a deterministic hashing embedder for tests.
- `providers/`: each provider keeps conversation history in its native format, so nothing is lost converting back and forth (Claude's thinking blocks and Gemini's thought signatures must be returned unchanged).
- `tools/registry.py`: turns typed Python functions into JSON-schema tools, validates arguments and catches failures so one bad tool call never crashes a run.
- `agent.py`: the loop, tracing (every step is recorded for evals) and cost accounting.

## Retrieval results

`evals/retrieval_handbook.jsonl`: 38 labelled questions over the sample handbook (30 paraphrased, 8 exact-term). A case passes when a passage from the right file containing the expected phrase is returned.

| mode | recall@1 | recall@3 | recall@5 | MRR |
|---|---|---|---|---|
| keyword (BM25) | 74% | 82% | 89% | 0.790 |
| **vector (gemini-embedding-2)** | **100%** | **100%** | **100%** | **1.000** |
| hybrid, equal weights | 82% | 95% | 100% | 0.893 |
| hybrid, keyword weight 0.3 | 89% | 97% | 100% | 0.941 |
| hybrid, keyword weight 0.05 | 95% | 100% | 100% | 0.974 |

Findings that changed the design:

1. **Hybrid search made results worse.** It is the textbook default, but here even a small keyword weight pushed wrong passages to the top: with rank fusion, a weak keyword match outweighs the small score gap between vector ranks 1 and 2. So the default is `auto`: vector search when embeddings exist, keyword search when they do not. Hybrid stays available (`--mode hybrid`).
2. **The embedding model mattered more than the fusion method.** On a code-search query, `gemini-embedding-001` ranked the right function 31st; `gemini-embedding-2` ranked it 1st.
3. **Chunking bugs hide as "bad search".** Python comments (`# ...`) were first parsed as Markdown headings, splitting code mid-function. Fixing the chunker, not tuning search, fixed those results.

Milestone 3 added a 3-page PDF and 5 questions about it (43 cases, 38 chunks): vector search scores 98% recall@1, 100% recall@5. The one miss ("how much did the outage cost") is a fact mentioned once on a mixed-topic PDF page, while a whole document covers the outage itself; it is found at rank 2.

Caveat: this is a small corpus. The test set and tool are in the repo so the numbers can be re-checked on larger document sets.

## Citation checking in practice

Two real runs with Gemini 3.1 Flash-Lite (free tier):

| Run | First draft | After repair |
|---|---|---|
| [Board briefing](examples/reports/board-briefing.md) (documents + PDF) | 8/8 verified | no repair needed |
| [RAG explainer](examples/reports/rag-explainer.md) (web) | 0/5 verified: all 5 cited search snippets the agent never opened | 1/1 verified: the agent fetched the article and rewrote the report |

Known limits, and what milestone 4 addresses:

- **A verified citation is not a supported claim.** The board briefing cites the right passage for "health checks were updated", but the source lists that as a *planned* action item. Checking that a passage actually supports the sentence needs a judge model.
- Web citations point at a whole page; document citations point at exact lines.
- With Wikipedia as the only search backend, small models still write question-style queries that keyword search handles poorly. A Tavily key gives general web search.

## Roadmap

- [x] **M1 Agent core**: provider interface, Gemini and Claude adapters, tool registry, document and web tools, CLI, cost tracking, tests, CI
- [x] **M2 Retrieval (RAG)**: structure-aware chunking, embeddings, persistent incremental index, keyword/vector/hybrid search, retrieval evals
- [x] **M3 Web search and reports**: web search (Wikipedia/Tavily), PDF support, citation checking with automatic repair, Markdown reports, redirect-safe fetching
- [ ] **M4 Answer evals**: question set, claim-support judging (does the cited passage back the sentence?), answer correctness, regression runs in CI
- [ ] **M5 More providers**: OpenAI and local models (Ollama), plus a per-model price table for Gemini
- [ ] **M6 Web UI and deployment**: streaming UI, Docker, live demo
- [ ] **M7 Benchmarks**: cost, latency and quality comparison across models and settings

## Development

```bash
pytest -q
ruff check src tests
```

## License

MIT
