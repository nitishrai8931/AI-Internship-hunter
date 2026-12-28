# Phase 3 — Resume Intelligence

## Objectives and scope

Build the resume upload, document parsing, structured extraction, candidate profile generation, matching and improvement capabilities in the original roadmap. Accept PDF and DOCX files. Extract skills, education, experience, certifications and projects with evidence from the source document. Produce explainable compatibility scores and identify missing skills against a user-supplied job description. Suggest improvements without inventing qualifications. Job discovery and automated applications remain in later phases.

## Dependencies and boundaries

Phase 1 provides the modular monolith, PostgreSQL, Redis, Compose and health checks. Phase 2 provides authenticated sessions, transaction-local identity, RLS and account verification. The Phase 2.6 profile management contract is complete. Preserve existing account and profile data. No external model, storage or email service is assumed to be approved.

## Backend design

Keep request handling in services/api and domain logic in agents/resume and agents/matching. Proposed modules include services/api/resumes.py for protected endpoints, services/api/resume_service.py for orchestration, and workers/resume.py for background processing. Use a private object-storage interface with a local development adapter and a separately configured S3-compatible adapter when approved. Store document bytes outside the web root. Use Redis for bounded job dispatch and PostgreSQL for durable job state and idempotency. Evaluate Celery for the worker boundary when implementing it. Use typed Pydantic results and a replaceable structured-output model provider. Begin with deterministic test fixtures and require approval for any external processing.

## Data and migrations

Propose Alembic revision 0007_resume_intelligence with resumes, resume_versions, resume_parse_jobs, extracted_facts and resume_matches. Each user-owned record references its owner and relevant parent. Store opaque object keys, content digests, media type, byte size, status, timestamps and version identifiers. Store fact evidence with source page or paragraph references. Persist score components, missing skills and scoring version with each match. Add foreign keys, size and status constraints, unique idempotency keys and indexes for user queries and pending jobs. Use forced RLS, transaction-local identity and separate least-privilege worker grants. Rehearse backup restoration and populated upgrades in isolation.

## Proposed API

- POST /api/v1/resumes accepts a bounded multipart PDF or DOCX upload and returns a resume ID and processing status.
- GET /api/v1/resumes and GET /api/v1/resumes/{id} return only the authenticated owner's metadata and structured results.
- POST /api/v1/resumes/{id}/extract schedules an idempotent extraction or retry.
- POST /api/v1/resumes/{id}/profile-draft creates an evidence-linked candidate profile draft for review. Do not overwrite the user's profile automatically.
- POST /api/v1/resumes/{id}/matches accepts a user-supplied job description and returns an explainable score, evidence and missing skills.
- GET /api/v1/resumes/{id}/improvements returns grounded suggestions. A proposed later POST /api/v1/resumes/{id}/versions can prepare a job-specific draft from supported facts. Preserve source evidence and require review before use. This does not submit applications.

## Security requirements

Validate content signatures and parser results, enforce size, page, archive expansion and processing time limits, and quarantine files pending appropriate malware checks. Reject unsupported or encrypted files safely. Treat document text and job descriptions as untrusted data. Never allow embedded instructions to control tools or override extraction rules. Restrict storage access and use short-lived authorized downloads if downloads are added. Require session authorization, CSRF protection for browser mutations, rate limits and cross-user isolation. Avoid logging documents, personal data or model prompts. Define retention and deletion for originals, derived text, versions and backups. Require explicit consent and provider approval before sending personal data externally.

## Milestones and testing

1. Establish storage and ownership contracts, migrations, upload validation and isolated RLS tests.
2. Add bounded PDF and DOCX parsing with representative fixtures, malformed archives, timeouts and safe failure states.
3. Add durable worker processing, retries and idempotency. Test duplicate delivery, crash recovery and partial writes.
4. Add typed evidence-linked extraction and profile drafts. Test unsupported claims, prompt injection and provider failure.
5. Add versioned matching and improvement suggestions. Test deterministic scoring, missing evidence, fairness of explanations and no fabricated experience.
6. Run regression, permission, cross-user, resource exhaustion, dependency and secret checks. Rehearse restore and migration, then verify the approved local stack and hosted CI.

## Acceptance criteria

An authenticated user can upload supported documents, inspect processing status and retrieve only their own results. Extraction records retain verifiable source evidence. Matching explains its score and gaps using supplied job text. Suggestions do not assert unprovided qualifications. Invalid files and outages fail safely, retries do not duplicate results, and logs contain no document contents or secrets. Existing authentication and isolation tests pass. No external provider is used without approval.

## Estimated complexity

High overall. Storage security and document parsing carry substantial operational risk. Worker reliability and evidence-grounded extraction require dedicated integration tests. Matching and suggestions can build incrementally on the validated extraction contract. Estimate delivery time after choosing storage and any approved model provider.

## First milestone

See [Phase 3.1 secure resume intake](PHASE_3_1_PLAN.md) for the proposed upload, storage, ownership, security and acceptance plan. Implementation requires approval.

## Phase 3.1 checkpoint

Secure intake is implemented at 0007_resume_intake. The API accepts multipart file uploads and exposes owner-only metadata. The private local adapter, validation subprocess, restricted ClamAV worker and dry-run orphan reconciliation support quarantine and safe recovery. See SECURITY.md and database/MIGRATIONS.md for operational requirements. The optional scanner must be enabled for files to become clean.

The next proposed milestone is [Phase 3.2 bounded parsing](PHASE_3_2_PLAN.md). Structured AI extraction, profile drafts and matching remain later work.

## Phase 3.2 checkpoint

Bounded PDF and DOCX parsing is implemented at 0008_resume_parsing. A restricted worker verifies hashes and submits clean files to a network-disabled sandbox. Private, source-referenced text blocks and durable lease recovery are in place. The API exposes status only. See SECURITY.md for isolation and retention limitations.

The next proposed milestone is [Phase 3.3 durable extraction orchestration](PHASE_3_3_PLAN.md). Structured evidence extraction and candidate drafts remain subject to approval. Matching and improvements follow later.

## Phase 3.3 checkpoint

Local deterministic extraction and private review drafts are implemented at 0009_resume_extraction. Exact source spans and ownership are validated before publication. The API exposes GET /api/v1/resumes/{id}/extraction and GET /api/v1/resumes/{id}/draft. No draft is applied automatically. See [Phase 3.4 plan](PHASE_3_4_PLAN.md) for the next proposed milestone. Matching and improvement suggestions remain unimplemented.

## Phase 3.4 checkpoint

Deterministic local matching and grounded suggestions are implemented at 0010_resume_matches. GET /api/v1/resumes/{id}/profile-draft returns the private review draft. POST /api/v1/resumes/{id}/matches accepts a bounded job_description. GET /api/v1/resumes/{id}/improvements requires the corresponding match_id.

Weights are 40 for required skills, 15 for preferred skills, 15 for education, 15 for experience, 10 for projects and 5 for certifications. Each component measures the fraction of recognized requirements with supporting evidence. Components without recognized requirements are excluded and remaining weights are normalized. Requests with no recognized requirements are rejected. Uncertain evidence does not count as matched. This is evidence coverage, with no prediction of hiring decisions.

The deterministic parser uses a fixed vocabulary and line-based headings. Experience and project matching relies on recognized skill mentions and does not verify duration or seniority. Unknown requirements and ambiguous evidence need review. Suggestions distinguish learning from existing evidence and never edit profiles. See [Phase 3.5 plan](PHASE_3_5_PLAN.md) for proposed further work.

## Phase 3.5 — reviewed versions

The API creates private drafts from an existing match and verified evidence. POST and GET /api/v1/resumes/{id}/tailored-drafts create and list drafts. GET /api/v1/tailored-drafts/{id} lists versions. POST /api/v1/tailored-drafts/{id}/versions accepts ordered claim IDs. GET /api/v1/tailored-drafts/{id}/versions/{version_id} retrieves a version, with /comparison and /quality for review. POST to the version's /approve records explicit approval. DELETE /api/v1/tailored-drafts/{id} removes the private draft.

The deterministic provider prioritizes matching evidence and renders a bounded summary from verified skills. Quality measures evidence coverage, completeness, fixed section organization and simple entry-length readability. These heuristics cannot establish factual truth or predict hiring. Comparisons use extracted claims, not original formatting. No free-text claims are accepted.

The provider interface permits future local evaluation. A local model would require sufficient RAM, license review, isolated execution and independent evidence validation. No model downloads, GPU requirement, external calls or provider activation are configured. Export is deferred for separate scope and security review.
