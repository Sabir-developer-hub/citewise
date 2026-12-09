# Postmortem: database outage on 14 March 2026

## Summary
From 09:12 to 10:47 UTC the primary PostgreSQL cluster in eu-west was unavailable. Dashboards
failed to load for 38% of customers. Total impact: 95 minutes.

## Root cause
A schema migration added an index without the CONCURRENTLY option on the events table
(1.9 billion rows). The migration took an exclusive lock, queries piled up, and the connection
pool was exhausted. Automatic failover did not trigger because the primary was still
responding to health checks.

## Timeline
- 09:10 Migration deployed by the release pipeline.
- 09:12 Error rate alerts fire; on-call engineer paged.
- 09:31 Incident declared; status page updated.
- 10:20 Migration identified as the cause and cancelled.
- 10:47 Connection pool recovered; all dashboards loading.

## What went well
The status page was updated within 20 minutes and customer support had a prepared message.

## Action items
1. Lint migrations in CI: block index creation without CONCURRENTLY on large tables (owner:
   platform team, due 31 March).
2. Make health checks run a real query so failover triggers when queries hang.
3. Add a runbook for cancelling long-running migrations.
