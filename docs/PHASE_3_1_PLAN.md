# Phase 3.1 — Secure resume intake plan

## Scope and dependencies

This is a proposal for approval. Phase 3.1 establishes secure upload, private storage and ownership metadata. It builds on active sessions, CSRF protection, transaction-local identity and forced PostgreSQL RLS. Phase 3 parsing, structured extraction, matching and suggestions follow in later milestones. No external processing or paid storage is assumed.

## API and storage

- POST /api/v1/resumes accepts one multipart PDF or DOCX from an authenticated active user with the existing origin and X-Auth-CSRF checks. Bound streaming reads before buffering, enforce quotas and return an opaque ID and status.
- GET /api/v1/resumes and GET /api/v1/resumes/{id} return owner-only metadata. Return 404 for missing or other-user IDs. Do not expose storage paths or document content.
- Use a private storage interface and a local development adapter outside the web root, with server-generated random object keys. Keep uploads quarantined until validated and scanned. Restrict filesystem permissions and prevent path traversal. A private S3-compatible adapter is a later approved deployment choice.
- Define failure recovery for the database/object-store boundary, including orphan reconciliation and idempotent cleanup. Never overwrite an existing object on retry.

## Validation and malicious documents

Proposed initial limits are 10 MiB per upload, 1,000 DOCX archive entries and 50 MiB expanded size. Confirm limits with representative fixtures before release. Validate content signatures and structure rather than trusting MIME type or filename. Reject encrypted, malformed, unsupported and macro-enabled files. For DOCX, reject traversal, external relationships, nested archives and excessive expansion. For PDF, bound page count and processing time and reject unsupported active content. Run malware scanning in a restricted environment before release from quarantine. Fail closed if scanning is unavailable; do not present a development stub as production protection.

Treat document text as untrusted data. No document instructions may trigger tools or external actions. Keep document bytes, filenames and extracted personal information out of logs. Define upload rate limits, user storage quotas, retention, deletion and backup handling before public use.

## Proposed database changes

Propose Alembic 0007_resume_intake after 0006_email_verification. Start with app.resumes and app.resume_versions containing UUIDs, owner ID, parent ID, opaque object key, digest, validated media type, byte size, quarantine status and timestamps. Enforce foreign keys, size and status constraints, ownership consistency and indexes on owner and creation time. Use forced RLS and transaction-local identity. Grant only necessary column privileges to hunter_app. Separate scanning/processing privileges from API access. Decide whether a durable processing job table is needed in this milestone or the next.

Rehearse upgrade and restore from a verified logical backup on an isolated populated database. Check baseline counts, RLS, grants and Alembic consistency before any working database upgrade.

## Processing architecture and milestones

1. Define storage and scanner interfaces, threat model, limits, cleanup policy and synthetic fixtures.
2. Add schema and restricted grants, upload validation and private quarantine storage. Implement owner-only metadata endpoints and sanitized audit events.
3. Add a bounded scanner worker with durable status and idempotent transitions. Fail safely on scanner or storage outages. Keep parsing in a separate restricted process.
4. In later Phase 3 milestones, add bounded PDF/DOCX parsing, evidence-linked structured extraction, reviewable profile drafts and versioned matching as described in PHASE_3_PLAN.md.

## Verification and acceptance

Test valid and oversized uploads, mismatched signatures, malformed PDFs, ZIP bombs and traversal, external links, encrypted documents, scanner failure and timeout, storage/database failures, retries and orphan handling. Test unauthorized and CSRF requests, cross-user access, direct RLS and role permissions. Confirm logs contain no document content or credentials. Run backend and frontend regressions, lint and type checks, dependency and secret scans, isolated restore and migration checks, and Compose health checks. Require hosted CI before a checkpoint.

## Dependencies and complexity

Reuse FastAPI, SQLAlchemy, Alembic, PostgreSQL and Redis. Evaluate a maintained PDF parser, safe ZIP/XML handling and a malware scanner before adding dependencies. Use an approved scanner deployment and storage configuration for production. Intake is medium to high complexity due to hostile input handling and recovery across storage and database boundaries. Parser and model-provider work remain separately gated.
