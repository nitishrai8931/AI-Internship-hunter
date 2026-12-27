# Phase 3.3 — Durable extraction orchestration plan

## Scope and dependencies

Phase 3.1 provides quarantined private storage and malware scanning. Phase 3.2 adds clean-only parsing, durable leased jobs, bounded retries, source-referenced text blocks and a network-disabled parser sandbox. Reuse these contracts. Do not rebuild the scanner or parser.

The next roadmap milestone is evidence-grounded structured extraction of skills, education, experience, certifications and projects. This is a proposal for approval. No external provider, paid service, matching, application automation or UI is assumed.

## Architecture

- Add a durable extraction stage after a completed or explicitly accepted partial parse. Reference the immutable parse result, user and extraction version. Preserve source block IDs and evidence spans.
- Use typed Pydantic outputs and a replaceable provider interface. Begin with deterministic synthetic fixtures. Require explicit consent and separate approval before any external model receives personal data.
- Extend the existing worker orchestration with stage-specific claims, bounded retries, lease renewal or expiry, idempotency keys and atomic result publication. Keep credentials in restricted worker services. Use PostgreSQL as the durable source of truth and Redis only for optional dispatch signals.
- Distinguish transient outages from invalid output and unsupported documents. Use bounded backoff and a terminal failure state. Document safe operator recovery and retention cleanup.

## Data and API

Propose a forward-only migration after 0008_resume_parsing for extraction jobs, versioned candidate drafts and evidence references. Enforce composite ownership foreign keys, unique stage/version keys, forced RLS and narrow worker functions. Avoid raw text in audit events. Rehearse backup restoration and populated upgrades.

Expose only sanitized owner-scoped status. If required, add a CSRF-protected idempotent retry endpoint for terminal transient failures. Candidate drafts require user review and must never overwrite profile data automatically. Define separate authorization for any future draft retrieval.

## Security and reliability

Treat resume text as untrusted data. It cannot invoke tools, execute commands or override extraction instructions. Validate every claim against source evidence and represent missing information explicitly. Bound input, output, time, memory and provider cost. Reject unsupported claims and prevent sensitive logs.

Review per-job sandbox isolation, encrypted storage, retention enforcement and access controls before production. Monitor lease age, retry counts and failure codes without document contents.

## Milestones and acceptance

1. Define typed evidence contracts, retention and ownership boundaries.
2. Add migrations, restricted permissions and durable extraction orchestration.
3. Implement deterministic extraction fixtures and evidence validation. Introduce any provider only after separate approval.
4. Test crashes, expired leases, duplicate jobs, timeouts, malformed output, prompt injection, outages and cross-user access.
5. Run regressions, security scans, isolated restore and hosted CI. Require grounded claims and no personal text in logs.

Matching, improvement suggestions and job-specific versions remain later Phase 3 milestones. Complexity is high because evidence validation and reliable processing must work together.
