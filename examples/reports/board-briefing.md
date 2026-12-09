# Board Briefing: Kestrel Analytics

## Executive summary
* **Strong Financial Performance:** Annual recurring revenue (ARR) has grown to USD 4.2 million, representing a 38% year-over-year increase, with a healthy 112% net revenue retention [board-update-q3-2026.pdf:p1].
* **Operational Efficiency:** Gross margins have improved to 78%, supported by technical optimizations like utilizing spot instances for batch jobs [board-update-q3-2026.pdf:p1].
* **March Outage Resolution:** The March 2026 database outage resulted in USD 60,000 in customer service credits; systemic fixes, including CI linting to prevent unsafe migrations, have been implemented [board-update-q3-2026.pdf:p2, postmortem-2026-03-14.md:24].
* **Strategic Q4 Focus:** Priorities for the quarter include enhancing product performance (search indexing and latency reduction) and expanding international operations into the Netherlands [board-update-q3-2026.pdf:p3].

## Financial health
Kestrel is showing robust growth and efficiency. As of the Q3 2026 update, ARR stands at USD 4.2 million, reflecting a 38% increase compared to the previous year [board-update-q3-2026.pdf:p1]. Revenue retention is strong at 112% [board-update-q3-2026.pdf:p1]. Profitability is supported by a 78% gross margin, which was achieved through operational improvements, specifically moving batch processing tasks to spot instances [board-update-q3-2026.pdf:p1].

## The March 2026 outage
On 14 March 2026, the company experienced a 95-minute service outage affecting 38% of customers [postmortem-2026-03-14.md:4-5].

* **Cause:** The outage was triggered by a schema migration on the 1.9 billion-row events table that attempted to add an index without using the `CONCURRENTLY` option [postmortem-2026-03-14.md:8]. This caused an exclusive lock that exhausted the connection pool; because the primary database continued to respond to basic health checks, the automated failover did not trigger [postmortem-2026-03-14.md:9-11].
* **Cost:** The incident led to USD 60,000 in service credits issued to customers [board-update-q3-2026.pdf:p2].
* **Fixes:** The platform team implemented CI linting to automatically block non-concurrent index creations on large tables—a measure that has already prevented 7 unsafe migrations since April [board-update-q3-2026.pdf:p2, postmortem-2026-03-14.md:24]. Additionally, health checks were updated to execute actual database queries to ensure failover triggers during hangs, and a new runbook for cancelling long-running migrations was created [postmortem-2026-03-14.md:26-27].

## Q4 priorities
The executive team has outlined three primary objectives for Q4 2026:
1.  **Product:** Launch a new search index designed for large accounts [board-update-q3-2026.pdf:p3].
2.  **Performance:** Reduce p95 dashboard latency to under one second [board-update-q3-2026.pdf:p3].
3.  **Expansion:** Establish a formal payroll entity in the Netherlands [board-update-q3-2026.pdf:p3].

## Open questions
* The current documents do not specify the total current cash position or the expected runway.
* There is no information provided regarding the timeline for the Netherlands entity establishment beyond it being a Q4 priority.

---

## Sources

1. ✅ `board-update-q3-2026.pdf:p1`
   > Kestrel Analytics - Board update, Q3 2026 Highlights Annual recurring revenue reached USD 4.2 million, up 38 percent year over year. Net revenue retention was 112 percent. Gross margin improved to 78 percent after moving batch jobs to spot…
2. ✅ `board-update-q3-2026.pdf:p2`
   > Customers and product We signed 46 new Growth customers and 3 Enterprise customers in Q3. The EU region now hosts 41 percent of all customer data. The March database outage cost an estimated USD 60,000 in service credits. Migration linting…
3. ✅ `postmortem-2026-03-14.md:24`
   > 1. Lint migrations in CI: block index creation without CONCURRENTLY on large tables (owner:
4. ✅ `board-update-q3-2026.pdf:p3`
   > People and plans Headcount is 58, including 31 engineers. Voluntary attrition was 6 percent. Q4 priorities: launch the search index for large accounts, cut p95 dashboard latency below 1 second, and open a payroll entity in the Netherlands.
5. ✅ `postmortem-2026-03-14.md:4-5`
   > From 09:12 to 10:47 UTC the primary PostgreSQL cluster in eu-west was unavailable. Dashboards failed to load for 38% of customers. Total impact: 95 minutes.
6. ✅ `postmortem-2026-03-14.md:8`
   > A schema migration added an index without the CONCURRENTLY option on the events table
7. ✅ `postmortem-2026-03-14.md:9-11`
   > (1.9 billion rows). The migration took an exclusive lock, queries piled up, and the connection pool was exhausted. Automatic failover did not trigger because the primary was still responding to health checks.
8. ✅ `postmortem-2026-03-14.md:26-27`
   > 2. Make health checks run a real query so failover triggers when queries hang. 3. Add a runbook for cancelling long-running migrations.

## Verification

- citations: 8/8 verified
- ✅ the agent read the cited passage in this run · ⚠️ seen only as a search snippet · ❌ never read, out of range or missing
- Citation checks confirm *where* a claim comes from, not that the passage supports it.

## Run details

- Question: Write a briefing for a new board member: how is Kestrel doing financially, what happened with the March outage (cause, cost, fixes), and what are the Q4 priorities?
- Generated: 2026-12-10 01:53
- Provider / model: gemini / gemini-3.1-flash-lite
- 4 model calls, 3 tool calls, 4,678 input / 972 output tokens, cost n/a, 15.7s
