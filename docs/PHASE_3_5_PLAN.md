# Phase 3.5 — Resume intelligence quality and reviewed versions

## Scope

The roadmap calls for grounded resume improvements and job-specific resume versions. Phase 3.4 provides local evidence coverage scoring and contextual suggestions. Phase 3.5 is proposed work requiring separate approval. Job discovery, applications and outreach remain in later roadmap phases.

## Objectives

- Improve extraction and matching quality on diverse synthetic layouts and terminology.
- Propose job-specific resume drafts using only verified source evidence.
- Give users explicit review and editing controls before accepting any changes.
- Evaluate local model assistance only if deterministic methods show measurable gaps.

## Architecture

Keep the modular backend and existing private storage, PostgreSQL ownership controls and evidence contracts. Version extraction, scoring and draft generation independently. Add bounded durable jobs only when generation needs background execution. Preserve the original document and existing profile.

A typed provider interface may support deterministic generation and an optional locally hosted model. Evaluate hardware, licensing, isolation, cost and measured quality first. External providers require separate approval, explicit consent and privacy review. No external transfer is enabled by default.

## Proposed contracts

- Generate a private, versioned suggestion draft from a selected resume and match context.
- Retrieve only the owner's draft, evidence links and review state.
- Require an explicit action for accepting edits. Never automatically overwrite the original resume or user profile.
- Determine persistence, retention and deletion requirements before introducing a migration. Use composite ownership constraints, forced RLS and idempotent identifiers if new tables are necessary.

## Security and privacy

Treat documents and job descriptions as untrusted data. Require evidence for every factual statement, reject unsupported qualifications and prevent tool or network execution from document content. Distinguish recommendations from existing skills. Apply active-session checks, CSRF and origin protection to mutations, bounded input and rate limits.

Keep source text and model outputs out of logs. Define encryption, access, retention and deletion policies for originals, derived drafts and backups. A citation demonstrates provenance and does not establish factual truth.

## Evaluation and acceptance

1. Build synthetic evaluation fixtures with expected evidence, including ambiguous, negated and malicious inputs. Measure precision, recall and failure cases across layouts.
2. Compare deterministic and optional local model results against the same fixtures. Require independent evidence validation and human review.
3. Verify no invented dates, qualifications or achievements and no changes to the original document or profile without explicit action.
4. Test authorization, cross-user isolation, duplicate requests, resource limits, outages and safe retry behavior.
5. Rehearse any migration on a restored populated database. Run regression, lint, type, dependency and secret checks plus hosted CI.

## Risks

Quality varies with document layout, terminology and incomplete evidence. Model output can be plausible and unsupported. Production requires encrypted private storage, retention enforcement, operational monitoring and reviewed provider policies. Phase 3.5 implementation remains unapproved.
