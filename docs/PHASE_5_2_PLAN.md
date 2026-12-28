# Phase 5.2 proposal - application readiness and consent

Requires separate approval. Keep all tests offline and all delivery disabled.

1. Build a read-only readiness report covering current approval, evidence availability, opportunity freshness, required fields, provenance and employer-specific permissions. Treat missing authorization as blocking.
2. Bind a prospective consent record to the exact reviewed revision and opportunity fingerprint. Require explicit confirmation, expiration and revocation. Invalidate it on any material change.
3. Specify per-platform authorization, daily limits, duplicate keys, conflict handling and recovery from ambiguous outcomes. Model proposed actions separately from verified outcomes. No submitted state without trustworthy evidence.
4. Design owner-scoped audit history, retention, reconciliation and privacy controls. Rehearse any migration on restored data.
5. Test stale approval, suspended accounts, duplicate races, denied permissions, quota boundaries and rollback with local fixtures. Require hosted CI and a separate security decision before considering external actions.

Submission, browser automation, employer contact, outreach and deployment remain outside this proposal.
