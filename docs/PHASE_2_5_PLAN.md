# Phase 2.5 implementation plan

## Scope and sequencing

The roadmap places accounts, profiles, authorization and session isolation in Phase 2. It does not assign numbered subphases. Treat 2.5 as the proposed completion of account activation and email verification, subject to approval. Keep the current login and registration contracts compatible. No frontend changes or production rollout are included in this backend milestone.

## Proposed work

1. Define the activation lifecycle in docs and SECURITY.md. New registrations remain pending. Verification changes only pending accounts to active. Suspended and disabled accounts cannot be activated by a verification link. Existing active accounts retain their state. Define resend, expiration and recovery behavior.
2. Add a forward-only Alembic revision under services/api/migrations/versions/0006_email_verification.py and models in services/api/models.py. Store a unique token digest, user reference, creation and expiry times, consumption time and purpose. Use foreign keys, constraints, indexes and forced RLS. Add narrowly scoped functions and grants for token issuance and consumption, with fixed search paths and no direct runtime access to token material. Revoke outstanding tokens on successful verification or account restriction. Test upgrade and backup restoration before applying.
3. Implement services/api/verification.py and integrate with registration.py. Generate high-entropy tokens with secrets, store only digests in verification records, and consume tokens atomically with the account state change. Return generic responses for resend regardless of account existence. Enforce origin and CSRF checks, request size bounds and Redis IP and account limits. Fail closed on infrastructure outages. Never log tokens, email links or credentials.
4. Add a durable delivery outbox and a minimal sender interface. Protect delivery payloads containing tokens with encryption and separate key management, restrict worker access and expire payloads promptly. Use an explicitly local capture transport in tests. Require provider and secret configuration before real delivery. Make retries idempotent and bounded. Avoid token-bearing query strings in logs and referrers. Design a safe handoff for a future approved UI.
5. Extend sanitized security events for issuance, verification, rejection and resend. Update SECURITY.md, database/MIGRATIONS.md, docs/SESSIONS.md and PROGRESS.md. Document token and audit retention ownership, failure behavior and recovery procedures.

## Proposed API

- POST /api/v1/auth/verification/resend accepts an email and returns a generic 202 when eligible or unknown.
- POST /api/v1/auth/verification/confirm accepts a token in a JSON body and atomically consumes it. Return a generic invalid or expired response on failure. Require the same browser origin and custom CSRF header controls as login.

## Verification and acceptance

- Add tests/test_verification.py for validation, CSRF, generic responses, expiry, replay, concurrent consumption, restricted accounts, delivery failure and rate limiting.
- Extend disposable Compose integration tests to verify RLS, role grants, token confidentiality, outbox retries, audit sanitization and registration/login regression. Keep independent Redis instances for suites.
- Rehearse migration and restore using an isolated database, including existing active and restricted accounts. Verify row counts and schema consistency. Never delete existing volumes.
- Run backend lint and tests, database permission probes, dependency and secret scans, and hosted CI. Confirm no token leakage in responses or logs. Require explicit approval before implementation, migration or deployment.

## Separately scheduled work

- Production HTTPS termination, TLS to data stores, trusted proxy allowlists and production secret configuration belong to operations and deployment, broadly Phases 8 and 9. Phase 2.5 should preserve secure cookie and origin defaults and document the deployment prerequisites.
- Verification-specific throttling and audit events belong to Phase 2.5. Distributed abuse controls, monitoring, retention enforcement and incident procedures need an operational policy and belong to Phase 8. Review retention requirements before enabling real delivery.
- Dedicated vulnerability and secret scanning workflows, action runtime updates and broader dependency maintenance belong to Phase 8. Keep scoped scans in the Phase 2.5 acceptance checks.
- Public onboarding, deployment and any frontend verification experience require separate approval. The roadmap places public launch in Phase 9.
