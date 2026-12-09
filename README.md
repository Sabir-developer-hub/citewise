# citewise

A research agent that answers questions from your documents and the web, **cites every claim** down to the exact lines, and reports what each answer cost.

> Status: early development (milestone 2 of 7). See the roadmap below.

## Why

Most "chat with your docs" demos stop at a happy-path screenshot. citewise is built like production software:

- **Its own agent loop**, not a framework: tool calls, parallel execution, step limits, error recovery.
- **Provider-agnostic**: the loop talks to a small `Provider` interface. Gemini and Claude are supported; OpenAI and local models are planned.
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
| `citewise index <folder>` | Chunk and embed every text file (Markdown, text, code...). Re-running only re-embeds changed files. Use `--embedder none` for keyword search without an API. |
| `citewise search "<query>" --docs <folder>` | Show the top passages with citations. No LLM involved: fast and free. |
| `citewise ask "<question>" --docs <folder>` | The agent: searches, reads, answers with citations. Updates a stale index automatically. Add `--no-web` to keep it offline, `-v` to see tool results. |
| `citewise eval-retrieval --docs <folder> --cases <file.jsonl>` | Score search quality (recall@k, MRR) on a labelled test set and compare modes. |

## How it works

```
question ─► Agent loop ─► Provider (Gemini, Claude, ...) ─► model turn
               ▲                                              │
               │              tool calls (parallel)           ▼
               └──── ToolRegistry ◄── search_documents / read_document / fetch_url
                                            │
                               Index (.citewise/ next to your docs)
                     chunks.jsonl + vectors.npy + manifest (file hashes)
```

- `rag/chunker.py`: splits Markdown at headings and Python at `class`/`def`, keeping exact line ranges so every passage can be cited as `file:start-end`.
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

Caveat: this is a small corpus (35 chunks). The test set and tool are in the repo so the numbers can be re-checked on larger document sets.

## Roadmap

- [x] **M1 Agent core**: provider interface, Gemini and Claude adapters, tool registry, document and web tools, CLI, cost tracking, tests, CI
- [x] **M2 Retrieval (RAG)**: structure-aware chunking, embeddings, persistent incremental index, keyword/vector/hybrid search, retrieval evals
- [ ] **M3 Web search and reports**: search API tool, PDF support, citation checking, Markdown report output
- [ ] **M4 Answer evals**: question set, citation accuracy and answer correctness scoring, regression runs in CI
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
