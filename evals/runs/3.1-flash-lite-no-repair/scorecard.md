# Answer eval: answers_handbook.jsonl

12 cases (10 answerable, 2 unanswerable) · agent: gemini-3.1-flash-lite · judge: gemini-3.5-flash-lite

| metric | score |
|---|---|
| Fact recall (answerable) | 93% (25/27) |
| Correct abstention (unanswerable) | 100% (2/2) |
| Citations verified (deterministic) | 100% (23/23) |
| Claims supported (judge) | 76% (19/25) |
| Claims partial / unsupported | 2 / 4 |
| Uncited sentences with numbers | 4 |
| Cases needing citation repair | 0 |
| Latency p50 / max | 15.7s / 56.2s |
| Cost | $0.0157 |

## Per case

| case | facts | citations | claims ok/partial/unsup | repairs | calls | time |
|---|---|---|---|---|---|---|
| leave | 3/3 | 2/2 | 2/0/0 | 0 | 3 | 56s |
| lost-laptop | 3/3 | 1/1 | 1/0/0 | 0 | 3 | 17s |
| outage-cause | 1/3 | 3/3 | 0/0/4 | 0 | 2 | 20s |
| outage-cost | 2/2 | 1/1 | 2/0/0 | 0 | 3 | 9s |
| action-items | 2/2 | 1/1 | 1/0/0 | 0 | 5 | 19s |
| growth-price | 3/3 | 3/3 | 3/0/0 | 0 | 3 | 6s |
| eu-data | 3/3 | 3/3 | 3/0/0 | 0 | 3 | 12s |
| deploys | 3/3 | 4/4 | 3/1/0 | 0 | 3 | 13s |
| q3-numbers | 2/2 | 2/2 | 2/0/0 | 0 | 3 | 6s |
| learning | 3/3 | 3/3 | 2/1/0 | 0 | 3 | 7s |
| ceo-salary | abstained ✓ | 0/0 | 0/0/0 | 0 | 7 | 22s |
| stock-options | abstained ✓ | 0/0 | 0/0/0 | 0 | 6 | 16s |

## Findings

- **outage-cause**, unsupported: "The database outage on March 14, 2026, lasted for 95 minutes, occurring from 09:12 to 10:47 UTC." [postmortem-2026-03-14.md:3]: Passage [postmortem-2026-03-14.md:3] only shows the title and '## Summary' and does not contain the duration, dates, or times.
- **outage-cause**, unsupported: "The outage was caused by a schema migration that attempted to add an index to the "events" table (which contains 1.9 billion rows) without using the `CONCURRENTLY` option." [postmortem-2026-03-14.md:7]: Passage [postmortem-2026-03-14.md:7] only shows the header '## Root cause' and does not contain the details about the schema migration or rows.
- **outage-cause**, unsupported: "Connection Exhaustion: Incoming queries piled up, leading to a complete exhaustion of the connection pool." [postmortem-2026-03-14.md:7]: Passage [postmortem-2026-03-14.md:7] only shows the header '## Root cause' and does not contain information about connection exhaustion.
- **outage-cause**, unsupported: "Failed Failover: Because the primary database remained responsive to health checks, the automatic failover mechanism did not trigger, requiring manual intervention to cancel the migration." [postmortem-2026-03-14.md:7, postmortem-2026-03-14.md:13]: Passages [postmortem-2026-03-14.md:7] and [postmortem-2026-03-14.md:13] only show headers ('## Root cause', '## Timeline') and do not contain the failover details.
- **deploys**, partial: "Additionally, ensure that you follow security best practices, such as using hardware security keys for the source code host and cloud provider, as unauthorized or insecure access could impact the stability of the production environment." [security-policy.md:5-6]: The passage mentions hardware security keys are mandatory for the admin console, cloud provider, and source code host, but does not state the specific reason that 'unauthorized or insecure access could impact the stability of the production environment'.
- **learning**, partial: "Note that unused budget does not carry over to the following year." [employee-handbook.md:29]: Passage cuts off at 'does', missing 'not carry over' (though the sentence fragment is part of the sentence, the specific passage cited only has 'does'). Wait, let's check the text: passage [employee-handbook.md:29]: '...Unused budget does'. The claim adds 'not carry over' which is not in that specific passage text snippet.
- **outage-cause**, missing fact: a schema migration added an index without the CONCURRENTLY option
- **outage-cause**, missing fact: the exclusive lock caused the connection pool to be exhausted
