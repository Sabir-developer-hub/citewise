# Answer eval: answers_handbook.jsonl

12 cases (10 answerable, 2 unanswerable) · agent: gemini-3.1-flash-lite · judge: gemini-3.5-flash-lite

| metric | score |
|---|---|
| Fact recall (answerable) | 100% (27/27) |
| Correct abstention (unanswerable) | 100% (2/2) |
| Citations verified (deterministic) | 100% (26/26) |
| Claims supported (judge) | 89% (25/28) |
| Claims partial / unsupported | 1 / 2 |
| Uncited sentences with numbers | 1 |
| Cases needing citation repair | 1 |
| Latency p50 / max | 19.6s / 45.9s |
| Cost | n/a (free tier) |

## Per case

| case | facts | citations | claims ok/partial/unsup | repairs | calls | time |
|---|---|---|---|---|---|---|
| leave | 3/3 | 2/2 | 1/0/1 | 0 | 3 | 11s |
| lost-laptop | 3/3 | 3/3 | 3/0/0 | 0 | 3 | 14s |
| outage-cause | 3/3 | 4/4 | 4/0/0 | 0 | 3 | 10s |
| outage-cost | 2/2 | 1/1 | 2/0/0 | 0 | 3 | 11s |
| action-items | 2/2 | 1/1 | 1/0/0 | 0 | 7 | 46s |
| growth-price | 3/3 | 3/3 | 3/0/0 | 0 | 3 | 18s |
| eu-data | 3/3 | 2/2 | 2/0/0 | 0 | 3 | 23s |
| deploys | 3/3 | 5/5 | 3/1/1 | 1 | 5 | 21s |
| q3-numbers | 2/2 | 2/2 | 2/0/0 | 0 | 3 | 20s |
| learning | 3/3 | 3/3 | 4/0/0 | 0 | 3 | 15s |
| ceo-salary | abstained ✓ | 0/0 | 0/0/0 | 0 | 7 | 27s |
| stock-options | abstained ✓ | 0/0 | 0/0/0 | 0 | 6 | 37s |

## Findings

- **leave**, unsupported: "Regarding unused leave, employees may carry over up to 5 days into the following year; any remaining unused days expire on 31 March." [employee-handbook.md:19]: Passage 19 is about sick leave and does not mention carrying over annual leave or expiration dates.
- **deploys**, unsupported: "Process: Changes are deployed automatically upon merging to the `main` branch." [onboarding.md:18]: Passage [onboarding.md:18] only contains the heading '## Deployments' and does not mention merging to main.
- **deploys**, partial: "Safety: Caution is required with database schema migrations; for instance, adding indices to large tables should be done using the `CONCURRENTLY` option to avoid exclusive locks and service outages." [postmortem-2026-03-14.md:7-9]: Passage mentions a root cause where an index was added without CONCURRENTLY causing a lock and outage, but does not explicitly prescribe rules or mention 'service outages'.
