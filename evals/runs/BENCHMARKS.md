# Benchmarks

| run | what changes | questions answered |
|---|---|---|
| gemini-3.1-flash-lite | baseline: vector search, 1 repair round | 12/12 |
| gemini-3.5-flash-lite | a newer, pricier model | 12/12 |
| 3.1-flash-lite-keyword-search | BM25 keyword search instead of embeddings | 11/12 |
| 3.1-flash-lite-no-repair | citation repair turned off | 12/12 |

| run | agent model | fact recall | abstention | citations ok | claims supported | repairs | calls/q | tokens/q | p50 latency | cost/q |
|---|---|---|---|---|---|---|---|---|---|---|
| gemini-3.1-flash-lite | gemini-3.1-flash-lite | 100% | 100% | 100% | 89% | 1/12 | 4.1 | 5,354 | 20s | ~$0.00156 |
| gemini-3.5-flash-lite | gemini-3.5-flash-lite | 93% | 100% | 100% | 89% | 0/12 | 4.4 | 6,485 | 20s | $0.00239 |
| 3.1-flash-lite-keyword-search | gemini-3.1-flash-lite | 100% | 100% | 100% | 81% | 0/11 | 3.8 | 4,587 | 11s | $0.00137 |
| 3.1-flash-lite-no-repair | gemini-3.1-flash-lite | 93% | 100% | 100% | 76% | 0/12 | 3.7 | 4,450 | 16s | $0.00130 |
