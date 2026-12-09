# citewise

A research agent that answers questions from your documents and the web, **cites every claim**, and reports exactly what each answer cost.

> Status: early development (milestone 1 of 7). See the roadmap below.

## Why

Most "chat with your docs" demos stop at a happy-path screenshot. citewise is built like production software:

- **Its own agent loop**, not a framework: tool calls, parallel execution, step limits, error recovery.
- **Provider-agnostic**: the loop talks to a small `Provider` interface. Gemini and Claude are supported; OpenAI and local models are planned.
- **Cost and latency tracking** on every run: tokens, prompt-cache hits, dollars and seconds.
- **Safe tools**: document access is sandboxed to one folder, and the web reader blocks private and local addresses (SSRF protection). Tool output is treated as data, not instructions.
- **Tested offline**: a scripted fake provider lets the whole loop run in CI without an API key.

## Quick start

```bash
python -m venv .venv
.venv\Scripts\activate          # Windows  (source .venv/bin/activate on macOS/Linux)
pip install -e ".[dev]"

copy .env.example .env          # then add GEMINI_API_KEY (free tier) or ANTHROPIC_API_KEY
citewise ask "Why was the Falcon beta delayed, and what did it cost?" --docs examples/docs
```

Real output (Gemini 3.5 Flash, free tier):

```
  → list_documents()
  → read_document(path='falcon-status.md')
  → read_document(path='meeting-2026-07-02.md')
The Falcon beta was delayed because the payment provider integration failed its
security review [falcon-status.md:5]. The two-week delay cost approximately
USD 9,000 in contractor time [falcon-status.md:11]. ...
[done · 3 model calls · 3 tool calls · 1,769 in / 1,579 out tokens · 15.1s]
```

Every citation points at the exact lines the claim came from.

| Provider | Flag | Key | Default model |
|---|---|---|---|
| Google Gemini | `--provider gemini` | `GEMINI_API_KEY` | `gemini-3.5-flash` (free tier) |
| Anthropic Claude | `--provider claude` | `ANTHROPIC_API_KEY` | `claude-opus-5-5` |

Set `CITEWISE_PROVIDER` in `.env` to change the default.

## How it works

```
question ─► Agent loop ─► Provider (Claude, ...) ─► model turn
               ▲                                       │
               │            tool calls (parallel)      ▼
               └──────── ToolRegistry ◄─── list_documents / read_document / fetch_url
```

- `providers/`: each provider keeps conversation history in its native format, so nothing is lost converting back and forth (for example, Claude's thinking blocks must be returned unchanged).
- `tools/registry.py`: turns typed Python functions into JSON-schema tools, validates arguments and catches failures so one bad tool call never crashes a run.
- `agent.py`: the loop, tracing (every step is recorded for evals) and cost accounting.

## Roadmap

- [x] **M1 Agent core**: provider interface, Gemini and Claude adapters, tool registry, document and web tools, CLI, cost tracking, tests, CI
- [ ] **M2 Retrieval (RAG)**: chunking, embeddings, hybrid search over large document sets
- [ ] **M3 Web search and reports**: search API tool, citation checking, Markdown report output
- [ ] **M4 Evals**: question set, citation accuracy and answer correctness scoring, regression runs in CI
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
