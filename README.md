# citewise

A research agent that answers questions from your documents and the web, **cites every claim** down to the exact lines, and reports what each answer cost.

> Status: all 7 planned milestones are done. See the roadmap below.
> Example outputs: [board briefing from documents + PDF](examples/reports/board-briefing.md) · [web research report](examples/reports/rag-explainer.md)

![citewise web UI: a question, the agent's live steps, an answer with checked citations and the source list](docs/demo.gif)

*The local web UI (`citewise serve`): live agent steps, citation chips coloured by verification status, and source excerpts. Real run on Gemini 3.1 Flash-Lite: 4/4 citations verified, 4/4 claims supported by the judge, $0.0015, 5.6 s.*

## Why

Most "chat with your docs" demos stop at a happy-path screenshot. citewise is built like production software:

- **Its own agent loop**, not a framework: tool calls, parallel execution, step limits, error recovery.
- **Provider-agnostic**: the loop talks to a small `Provider` interface. Gemini, Claude, OpenAI and local models (Ollama) are supported, plus any OpenAI-compatible server.
- **Citations that are checked, then repaired**: every citation is verified against what the agent actually read in the run. Failures (a source never opened, a line range that does not exist, a search snippet cited as if it were the page) are sent back to the agent, which must read the source or drop the claim.
- **Retrieval that is measured, not assumed**: a labelled test set decides the search defaults (see [Retrieval results](#retrieval-results)).
- **Cost and latency tracking** on every run: tokens, prompt-cache hits, dollars and seconds.
- **Safe tools**: document access is sandboxed to one folder (hidden files excluded), and the web reader blocks private and local addresses (SSRF protection). Tool output is treated as data, not instructions.
- **Tested offline**: a scripted fake provider and a hashing embedder let everything run in CI without an API key.

## Before you start: you need an API key

citewise runs on a hosted language model, so it needs **your own API key** before it can answer anything. Keys go in a file named **`.env` in the project's root folder** (next to `pyproject.toml`):

1. Copy the template: `copy .env.example .env` (Windows) or `cp .env.example .env` (macOS/Linux).
2. Open `.env` and fill in the key for the provider you use, e.g. `GEMINI_API_KEY=...`, `ANTHROPIC_API_KEY=...` or `OPENAI_API_KEY=...`.
3. Set `CITEWISE_PROVIDER` in the same file to `gemini`, `claude` or `openai`.

`.env` is listed in `.gitignore`: never commit it or share your key. Get a key from [Google AI Studio](https://aistudio.google.com/apikey), the [Anthropic Console](https://console.anthropic.com/) or the [OpenAI platform](https://platform.openai.com/api-keys).

**A paid key is recommended.** citewise works on Gemini's free tier (every result in this README was produced on it), but:

- **Speed and quality depend on the provider and model behind your key.** Answers, citation accuracy and latency all change with the model; the numbers below are for Gemini 3.1 Flash-Lite and will differ on other models.
- **Free tiers are rate-limited.** Some Gemini models allow only about 20 requests per day, and one question takes 3 to 10 model calls. Free tiers can also run slower and may use your prompts for training. A paid key removes these limits, and a typical question costs a fraction of a cent (see the cost column in [Benchmarks](#benchmarks)).
- Document search uses Gemini embeddings, so `citewise index` needs a `GEMINI_API_KEY` even when another provider answers. Without one, use `citewise index <folder> --embedder none` for keyword search.

## Quick start

```bash
git clone https://github.com/Sabir-developer-hub/citewise.git
cd citewise
python -m venv .venv
.venv\Scripts\activate          # Windows  (source .venv/bin/activate on macOS/Linux)
pip install -e ".[dev]"

copy .env.example .env          # then put your API key in .env (see above)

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
| OpenAI | `--provider openai` | `OPENAI_API_KEY` | `gpt-5.4-mini` |
| Local models (Ollama) | `--provider ollama` | none | `qwen3:4b` |
| Any OpenAI-compatible server (LM Studio, vLLM, Groq, OpenRouter) | `--provider openai` + `OPENAI_BASE_URL` | the server's key | `--model ...` |

Set `CITEWISE_PROVIDER` in `.env` to change the default. Costs come from a dated price table in `pricing.py` (override with `CITEWISE_PRICES=prices.json`); on Gemini's free tier the reported cost is what the same run would cost on the paid tier, and local models cost $0.

## Web UI

```bash
pip install -e ".[web]"
citewise serve --docs examples/handbook        # then open http://127.0.0.1:8000
```

One page, no build step and no JavaScript libraries: ask a question, watch each tool call stream in, and read the answer with every citation shown as a chip (green: verified, amber: search snippet only, red: failed). Sources are listed with the exact cited text, and an optional switch runs the judge on each claim. The document folder is fixed when the server starts and the server listens only on this computer by default, so the page cannot point the agent at other files.

**Docker** (API keys come from your `.env` at run time, never baked into the image):

```bash
docker build -t citewise .
docker run --rm -p 8000:8000 --env-file .env citewise   # then open http://localhost:8000
```

CI builds the image on every push and checks that the container serves the page.

## Commands

| Command | What it does |
|---|---|
| `citewise index <folder>` | Chunk and embed every document (Markdown, text, code, PDF). Re-running only re-embeds changed files. Use `--embedder none` for keyword search without an API. |
| `citewise search "<query>" --docs <folder>` | Show the top passages with citations. No LLM involved: fast and free. |
| `citewise ask "<question>" [--docs <folder>]` | The agent: searches documents and/or the web, reads, answers with checked citations. Updates a stale index automatically. `--no-web` keeps it offline, `-v` shows tool results, `--strict` exits non-zero if a citation fails. |
| `citewise report "<question>" [--docs <folder>] --out report.md` | Same agent, written up as a Markdown report with an executive summary, a source list with quoted excerpts, and the verification results. Add `--judge` (also on `ask`) to have a second model check each claim against its cited passage. |
| `citewise eval-answers --cases <file.jsonl> --docs <folder>` | Run the agent on a question set and score fact recall, abstention, citations and claim support. Resumable. |
| `citewise eval-judge --cases <file.jsonl> --docs <folder>` | Measure the judge against hand-labelled verdicts. |
| `citewise serve [--docs <folder>]` | Local web UI (see [Web UI](#web-ui)). |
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
- `evals/judge.py`: the claim-support judge; each claim is shown with only its own cited passages and their section headings. `evals/judge_calibration.py` measures it.
- `providers/openai_compat.py`: one adapter for every Chat Completions server; broken tool-call JSON from small models becomes a recoverable tool error.
- `pricing.py`: dated per-model prices with prefix matching for versioned model names and a JSON override.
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

Known limits:

- **A verified citation is not a supported claim.** The board briefing cites the right passage for "health checks were updated", but the source lists that as a *planned* action item. Milestone 4's judge addresses this (below).
- Web citations point at a whole page; document citations point at exact lines.
- With Wikipedia as the only search backend, small models still write question-style queries that keyword search handles poorly. A Tavily key gives general web search.

## Answer quality: evals and a calibrated judge

Citation checks prove *where* a claim comes from. To check that the passage actually *supports* the claim, a judge model reads each cited sentence next to the exact text it cites and returns `supported`, `partial` (overstated, e.g. planned work described as done) or `unsupported`.

**Answer eval** ([`evals/answers_handbook.jsonl`](evals/answers_handbook.jsonl)): 12 questions with reference facts, 2 of which the documents cannot answer (the right answer is "not in the sources"). Baseline, agent Gemini 3.1 Flash-Lite, judge Gemini 3.5 Flash-Lite ([scorecard](evals/runs/gemini-3.1-flash-lite/scorecard.md)):

| metric | score |
|---|---|
| Fact recall | 100% (27/27) |
| Correct abstention on unanswerable questions | 100% (2/2) |
| Citations verified (deterministic) | 100% (26/26) |
| Claims supported (judge) | 89% (25/28): 1 partial, 2 unsupported |
| Latency p50 / max | 19.6 s / 45.9 s |

Both unsupported claims are real errors the deterministic checker cannot see: the agent read the passage, but cited the wrong line (a section heading, and the sick-leave line for a claim about carrying over annual leave).

**Evaluating the evaluator** ([`evals/judge_calibration.jsonl`](evals/judge_calibration.jsonl)): a judge is a model too, so it is measured against 28 hand-labelled claims (wrong lines, planned-vs-done, changed numbers, wrong document, dropped conditions). The key number is false passes: bad claims judged supported.

| judge version | exact agreement | supported vs not | false passes |
|---|---|---|---|
| v1: all passages in one shared list | 93% | 100% | 0/13, but missed a wrong-line citation in a live run |
| v2: each claim sees only its own passages | 89% | 93% | **2/13** |
| **v3: v2 + each passage's section heading + sharper definitions** | **93–96%** | **100%** | **0/13** |

v1 once approved a claim citing only a heading, borrowing support from a passage another claim cited. Isolating passages (v2) fixed that but made things worse: without context, "2. Add a runbook" read as completed work instead of an item under "Action items". v3 shows each passage with its section heading. Without the calibration set, v2 would have shipped.

```bash
citewise eval-answers --cases evals/answers_handbook.jsonl --docs examples/handbook --no-web --out eval-results
citewise eval-judge --cases evals/judge_calibration.jsonl --docs examples/handbook --max-false-passes 0
citewise ask "Have the outage action items been completed?" --docs examples/handbook --judge
```

Eval runs save each case as it finishes, so a run stopped by a free-tier quota resumes where it left off; `--rejudge` re-scores saved answers with the current judge without re-running the agent. The [answer-evals workflow](.github/workflows/answer-evals.yml) runs both weekly and on pull requests that touch the agent, and fails if the judge passes a bad claim or quality drops below the thresholds (it skips when no `GEMINI_API_KEY` secret is set).

## Benchmarks

The same 12 handbook questions, four configurations, every answer scored by the same judge (gemini-3.5-flash-lite). Free tier; cost is the paid-tier price per question from the dated table in `pricing.py`.

| configuration | fact recall | correct abstention | citations verified | claims supported | p50 latency | cost / question |
|---|---|---|---|---|---|---|
| **baseline**: gemini-3.1-flash-lite, vector search, 1 repair round | **100%** | 100% | 100% | **89%** | 20 s | ~$0.0016 |
| newer model: gemini-3.5-flash-lite | 93% | 100% | 100% | 89% | 20 s | $0.0024 |
| keyword (BM25) search instead of embeddings | 100% | 100% | 100% | 81% | **11 s** | $0.0014 |
| citation repair turned off | 93% | 100% | 100% | 76% | 13 s | **$0.0012** |

```bash
python scripts/benchmark.py            # runs what is missing (resumable), writes evals/runs/BENCHMARKS.md
citewise compare-runs evals/runs/gemini-3.1-flash-lite evals/runs/3.1-flash-lite-no-repair
```

What this shows:

- **The newer, pricier model was not better.** It missed two reference facts and cost about 50% more per question, mostly from extra tokens. Run the eval on your own questions before switching models.
- **Every configuration passed the citation checker at 100%, but the judge still found unsupported claims.** A citation can point to a real line the agent read and still not back the sentence (for example, citing a section heading). That gap is why the claim judge exists.
- **Keyword search was about twice as fast** (no embedding calls) and found every fact, but fewer claims were fully supported. With handbook-style documents that use the same words as the questions, BM25 is a reasonable cheap default; embeddings help when wording differs.
- **Turning off the repair round saved about 25% in cost**, but claim support and fact recall dropped. Repair only fired once in the baseline, so part of that gap is run-to-run variation.

Caveats, stated plainly: 12 questions is a small sample and each configuration ran once, so differences of one or two claims are within noise. The keyword run has 11 of 12 questions; the free-tier daily quota ran out before the last one, and re-running the script finishes it. The judge is the same model as the second row's agent, so that row may benefit from self-judging bias. Every answer and verdict is in [evals/runs](evals/runs/).

**OpenAI and local models.** `--provider openai` (also LM Studio, vLLM, Groq or OpenRouter through `OPENAI_BASE_URL`) and `--provider ollama` share one Chat Completions adapter. It is covered by offline tests against the SDK's real response types, including recovery when a small model emits broken tool-call JSON. It has not yet been run live in this repo: no OpenAI key was used, and the local model download was skipped. Results from those runs would be a welcome contribution.

## Roadmap

- [x] **M1 Agent core**: provider interface, Gemini and Claude adapters, tool registry, document and web tools, CLI, cost tracking, tests, CI
- [x] **M2 Retrieval (RAG)**: structure-aware chunking, embeddings, persistent incremental index, keyword/vector/hybrid search, retrieval evals
- [x] **M3 Web search and reports**: web search (Wikipedia/Tavily), PDF support, citation checking with automatic repair, Markdown reports, redirect-safe fetching
- [x] **M4 Answer evals**: answer question set, claim-support judge, judge calibration set, resumable eval runs, regression checks in CI
- [x] **M5 More providers**: OpenAI-compatible adapter (OpenAI, Ollama, LM Studio, Groq, OpenRouter...), dated price table with overrides, `compare-runs` model comparison
- [x] **M6 Web UI**: streaming single-page UI (`citewise serve`), Docker image checked in CI, demo recording
- [x] **M7 Benchmarks**: resumable benchmark script comparing models, search modes and the repair loop on quality, latency and cost

## Development

```bash
pytest -q
ruff check src tests
```

## License

MIT
