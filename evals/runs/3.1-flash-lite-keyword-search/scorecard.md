# Answer eval: answers_handbook.jsonl

11 cases (10 answerable, 1 unanswerable) · agent: gemini-3.1-flash-lite · judge: gemini-3.5-flash-lite

| metric | score |
|---|---|
| Fact recall (answerable) | 100% (27/27) |
| Correct abstention (unanswerable) | 100% (1/1) |
| Citations verified (deterministic) | 100% (23/23) |
| Claims supported (judge) | 81% (26/32) |
| Claims partial / unsupported | 3 / 3 |
| Uncited sentences with numbers | 0 |
| Cases needing citation repair | 0 |
| Latency p50 / max | 10.8s / 60.7s |
| Cost | $0.0150 |

## Per case

| case | facts | citations | claims ok/partial/unsup | repairs | calls | time |
|---|---|---|---|---|---|---|
| leave | 3/3 | 2/2 | 2/0/0 | 0 | 3 | 37s |
| lost-laptop | 3/3 | 3/3 | 1/2/0 | 0 | 3 | 11s |
| outage-cause | 3/3 | 2/2 | 0/1/3 | 0 | 2 | 4s |
| outage-cost | 2/2 | 2/2 | 4/0/0 | 0 | 3 | 12s |
| action-items | 2/2 | 2/2 | 3/0/0 | 0 | 6 | 8s |
| growth-price | 3/3 | 3/3 | 3/0/0 | 0 | 3 | 4s |
| eu-data | 3/3 | 2/2 | 3/0/0 | 0 | 4 | 12s |
| deploys | 3/3 | 3/3 | 3/0/0 | 0 | 3 | 13s |
| q3-numbers | 2/2 | 2/2 | 4/0/0 | 0 | 3 | 61s |
| learning | 3/3 | 2/2 | 3/0/0 | 0 | 3 | 5s |
| ceo-salary | abstained ✓ | 0/0 | 0/0/0 | 0 | 9 | 9s |

## Findings

- **lost-laptop**, partial: "Call the on-call security engineer." [security-policy.md:14-15]: The passage mentions the on-call security engineer as an alternative report method, but does not explicitly command 'Call the on-call security engineer' as a direct imperative without the alternative context.
- **lost-laptop**, partial: "Important: Do not attempt to investigate the loss yourself and do not delete any evidence." [security-policy.md:16-17]: The passage states 'Do not try to investigate on your own', but does not contain the part about not deleting any evidence.
- **outage-cause**, partial: "The database outage on March 14, 2026, lasted for 95 minutes, occurring from 09:12 to 10:47 UTC." [postmortem-2026-03-14.md:3]: The passage only mentions the title of the section, but not the duration of 95 minutes or the specific times.
- **outage-cause**, unsupported: "The outage was caused by a schema migration that attempted to add an index to the "events" table (which contains 1.9 billion rows) without using the `CONCURRENTLY` option." [postmortem-2026-03-14.md:7]: judge returned no verdict
- **outage-cause**, unsupported: "This resulted in an exclusive lock on the table, causing incoming queries to pile up and eventually exhausting the connection pool." [postmortem-2026-03-14.md:7]: judge returned no verdict
- **outage-cause**, unsupported: "Automatic failover was not triggered because the primary database remained responsive to health checks despite the blocked queries." [postmortem-2026-03-14.md:7]: judge returned no verdict
