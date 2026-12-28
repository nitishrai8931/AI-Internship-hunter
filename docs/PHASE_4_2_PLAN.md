# Phase 4.2 - authorized source evaluation and search

## Approval gate
No real provider is proposed or authorized yet. Before contacting one, obtain separate approval for the named official API or permitted feed. Record the official URL, owner, applicable terms and review date, authentication scopes, allowed operations, redistribution rights, attribution, retention and deletion obligations, quotas and costs. Reject ambiguous permissions and paid access. Require explicit approval before enabling ingestion.

## Implementation sequence
1. Test an adapter against approved offline samples. Map stable IDs, dates, compensation units, skills and location. Preserve unknown fields and provenance.
2. Restrict HTTPS destinations and redirects, block private addresses, bound response size and time, validate content type and schema, and keep credentials in secret storage. Never transmit candidate information.
3. Add a restricted ingestion role and shared per-provider quota enforcement. Respect Retry-After, bound retries and pagination, and record successful observations separately from failed attempts. Preserve prior listings during outages. Expire by known dates and flag stale data using the approved source policy.
4. Provide authenticated paginated search by title, location, mode, skills, type and experience. Exclude synthetic and expired results. Use parameterized filters and isolate private preferences with RLS.
5. Validate with fixture contract tests, malformed responses, redirects, throttling, outages, stale observations, conflicting IDs, duplicate pages, authorization and privacy tests. Rehearse any schema changes and require hosted CI.

Acceptance requires documented permission, reproducible attribution, bounded requests, repeatable ingestion, accurate filters and no personal data in provider traffic or logs. Scheduled discovery and application submission remain outside this milestone.
