# Phase 3.2 — Bounded resume parsing plan

## Scope

Build on Phase 3.1's authenticated intake, immutable private objects, SHA-256 integrity checks and clean-only release. This is a plan for approval. Parsing, AI extraction, matching and frontend work are not implemented here.

## Processing design

- Introduce a separately restricted worker that claims only clean versions using a durable lease and bounded retries. Recheck object integrity before parsing. Use idempotent results keyed by version and parser version.
- Parse PDFs and DOCX in a resource-limited process with time, memory, page, archive and text-size limits. Reject encrypted, malformed or unsupported files. Disable network access in the production parser boundary.
- Extract text and structural blocks with page or paragraph references. Preserve source ordering and record explicit partial or unsupported results. Do not execute embedded instructions, macros or links.
- Store bounded derived text privately with owner-scoped metadata, retention rules and restricted grants. Never put document contents in logs or error responses.

## Data and API

Propose a new Alembic revision after 0007_resume_intake for parse jobs, versioned results, source references and status constraints. Enforce composite ownership references, forced RLS and transaction-local identity. Restrict worker access to claimed jobs. Rehearse backup restoration and populated upgrades before applying.

Extend owner-only metadata endpoints with processing status and add an authenticated, CSRF-protected idempotent retry endpoint if needed. Return 404 for other users. Do not expose object keys or raw text by default.

## Verification and acceptance

Use synthetic PDFs and DOCX files covering layout, Unicode, malformed input, hostile archives, parser timeouts and resource exhaustion. Test hash mismatch, duplicate delivery, expired leases, retries, worker crashes, storage/database outages, RLS and cross-user access. Verify sanitized audit events and no document text in logs. Run existing backend/frontend checks, dependency and secret scans, Alembic consistency, isolated restore and hosted CI.

A clean document must produce bounded, source-referenced text; failures must remain private and retry safely. Choose maintained parser dependencies after reviewing security advisories. Structured AI extraction, candidate drafts and matching remain later milestones and require separate approval for external processing.
