# Phase 4.5 proposal and Phase 4 acceptance review

The offline adapter, catalog, deduplication, filtering, scoring and scheduling paths are implemented. Live authorized discovery and continuous operation remain open.

1. Obtain separate written provider and user authorization before any endpoint contact. Confirm attribution, licensing, deletion, quotas and revocation. Keep activation disabled otherwise.
2. Provision a least-privilege scheduler login and supervisor. Verify cleanup, bounded queues, lease recovery, suspension and concurrent cancellation under load. Alert on backlog, expired leases, repeated failures, quota exhaustion and ingestion delays.
3. Rehearse source freshness using signed-off samples. Verify stale, expired and unknown states during partial outages. Check cross-source identity conflicts and provenance.
4. Evaluate the 200-row window using labeled synthetic catalogs. Measure top-result relevance, missing evidence and latency. Review alternatives only if coverage warrants them.
5. Require network isolation review, restored migration rehearsals where applicable, security regression tests and hosted CI. Keep applications, outbound notifications and deployment out of scope.
