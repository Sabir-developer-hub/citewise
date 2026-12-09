# Product FAQ

## What does Kestrel do?
Kestrel turns product event data into dashboards and alerts. Customers send events through
our SDKs or a REST API, and can query them with SQL or the visual query builder.

## Which data sources are supported?
SDKs exist for JavaScript, Python, iOS and Android. Warehouse imports are supported from
BigQuery, Snowflake and Redshift, synced every hour.

## How long is data kept?
Raw events are kept for 13 months on the Growth plan and 25 months on Enterprise. Aggregated
dashboard data is kept for as long as the account is active.

## Where is data stored?
Customers choose the EU (Frankfurt) or US (Virginia) region when they sign up. Data never
leaves the chosen region, including backups.

## Can I delete a user's data?
Yes. The deletion API removes all events for a user ID within 7 days, which supports GDPR
right-to-erasure requests.
