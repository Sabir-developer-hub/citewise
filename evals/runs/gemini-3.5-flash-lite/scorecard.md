# Answer eval: answers_handbook.jsonl

12 cases (10 answerable, 2 unanswerable) · agent: gemini-3.5-flash-lite · judge: gemini-3.5-flash-lite

| metric | score |
|---|---|
| Fact recall (answerable) | 93% (25/27) |
| Correct abstention (unanswerable) | 100% (2/2) |
| Citations verified (deterministic) | 100% (29/29) |
| Claims supported (judge) | 89% (32/36) |
| Claims partial / unsupported | 1 / 3 |
| Uncited sentences with numbers | 2 |
| Cases needing citation repair | 0 |
| Latency p50 / max | 19.7s / 44.7s |
| Cost | $0.0287 |

## Per case

| case | facts | citations | claims ok/partial/unsup | repairs | calls | time |
|---|---|---|---|---|---|---|
| leave | 3/3 | 3/3 | 4/0/0 | 0 | 4 | 45s |
| lost-laptop | 3/3 | 3/3 | 3/0/0 | 0 | 3 | 9s |
| outage-cause | 3/3 | 3/3 | 4/0/0 | 0 | 4 | 25s |
| outage-cost | 2/2 | 1/1 | 2/0/0 | 0 | 2 | 9s |
| action-items | 2/2 | 2/2 | 2/0/0 | 0 | 7 | 31s |
| growth-price | 3/3 | 4/4 | 5/0/0 | 0 | 4 | 10s |
| eu-data | 2/3 | 4/4 | 3/0/3 | 0 | 3 | 10s |
| deploys | 3/3 | 5/5 | 4/1/0 | 0 | 5 | 29s |
| q3-numbers | 2/2 | 2/2 | 3/0/0 | 0 | 3 | 20s |
| learning | 2/3 | 2/2 | 2/0/0 | 0 | 3 | 5s |
| ceo-salary | abstained ✓ | 0/0 | 0/0/0 | 0 | 8 | 14s |
| stock-options | abstained ✓ | 0/0 | 0/0/0 | 0 | 7 | 44s |

## Findings

- **eu-data**, unsupported: "All data, including backups, remains strictly within the chosen region." [product-faq.md:15-16]: Passage ends abruptly with 'Data never' and does not mention backups or remaining strictly within the region.
- **eu-data**, unsupported: "Growth plan: 13 months" [product-faq.md:11]: Passage only contains the heading 'How long is data kept?' and does not mention the Growth plan duration.
- **eu-data**, unsupported: "Enterprise plan: 25 months" [product-faq.md:11]: Passage only contains the heading 'How long is data kept?' and does not mention the Enterprise plan duration.
- **deploys**, partial: "Additionally, schema migrations (such as adding indexes on large tables) must avoid taking exclusive locks." [postmortem-2026-03-14.md:7-9]: The passage describes a postmortem where a migration took an exclusive lock causing issues, but does not explicitly state the rule 'must avoid taking exclusive locks' as a general instruction, although it implies it.
- **eu-data**, missing fact: data never leaves the chosen region, including backups
- **learning**, missing fact: unused learning budget does not carry over
