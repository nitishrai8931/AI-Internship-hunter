# Phase 3.4 — Resume intelligence and evidence validation

## Scope

The original roadmap calls for structured candidate profiles, explainable resume-to-job matching, missing skills and grounded improvement suggestions. Phase 3.3 supplies private, evidence-linked deterministic drafts. Phase 3.4 should build on those drafts, with user review before any profile changes. Job discovery, automatic applications and recruiter outreach remain separate phases.

This is a plan for approval. No provider, matching endpoint or frontend is implemented by this document.

## Proposed architecture

Keep orchestration in the modular backend with a separately scoped worker where processing is long-running. Put domain contracts and deterministic scoring in agents/resume and agents/matching, with thin authenticated routes in services/api. Reuse PostgreSQL jobs, leases, ownership constraints and the existing evidence contract. Store inputs and results with explicit algorithm versions and idempotency identifiers. Bound job descriptions and output sizes.

Start with local deterministic extraction and scoring. Evaluate a locally hosted model if additional recall is needed, including hardware, isolation, license and measured quality. An external provider is a separately approved option only after consent, privacy, retention, cost and data-transfer review. No document is transmitted by default. Use a replaceable typed provider interface and validate structured output independently.

## Evidence and security

Require every factual claim and suggestion to cite existing source spans. Reject unsupported claims, fabricated qualifications and invented dates. Treat resumes and job descriptions as untrusted data, including embedded instructions. Models must not use tools, network access or secrets. A source span proves provenance and still requires human review for interpretation. Preserve missing and uncertain information.

Use active sessions, origin and CSRF protection for mutations, per-user quotas and forced RLS. Keep worker credentials separate, scope all queries to the owner and use transaction-local identity. Never log prompts, document text or model outputs. Define retention and deletion for job descriptions, derived results and backups. Review external provider terms and obtain explicit consent before enabling any transfer.

## Proposed contracts

- Retrieve the existing private candidate draft for review. Any future application to the user profile must be a separate explicit, field-allowlisted action.
- Propose POST /api/v1/resumes/{id}/matches for a bounded user-supplied job description. Return a versioned explainable score, evidence-backed components and missing skills.
- Propose GET /api/v1/resumes/{id}/improvements for grounded suggestions. Suggestions must distinguish advice from existing qualifications.
- Decide retention and persistence before introducing match tables. If needed, use composite owner foreign keys, unique idempotency keys and forced RLS in a rehearsed forward migration.

## Milestones and acceptance

1. Define typed contracts, evidence validation and synthetic evaluation fixtures. Reject unsupported output and injection attempts.
2. Implement deterministic matching with documented weights and stable explanations. Test missing evidence, equivalent inputs and score boundaries.
3. Add grounded improvement suggestions and explicit review semantics. Test that no profile or resume is overwritten.
4. Add protected API and any required durable jobs, bounded retries and sanitized audit events. Verify cross-user access, CSRF, worker outages, replay and permission boundaries.
5. Rehearse migration restoration with populated synthetic data, run backend and frontend regressions, lint, type checks, dependency and secret scans, and hosted integration CI.

## Risks and estimates

Complexity is high. Evaluate precision and recall on approved synthetic fixtures before adding providers. Layout variability, ambiguous evidence and biased scoring require review. Production also needs private encrypted storage, retention enforcement, monitoring and approved operational policies. Model integration and job-specific resume generation require separate scope and approval.