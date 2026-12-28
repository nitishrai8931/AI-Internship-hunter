# Phase 5.1 proposal - private application preparation

Approval required before implementation. Plan a local preparation workflow only. No submissions, browser automation, recruiter contact or live source activation.

1. Accept an owner-authorized resume version and a permitted opportunity snapshot. Use synthetic jobs until source rights are approved. Validate provenance and expiration.
2. Design private application drafts, version history, idempotency and duplicate prevention. Rehearse migration and restoration with forced RLS, owner checks, bounded retention and deletion.
3. Prepare reviewable material from evidence references. Flag unsupported claims and require user corrections. Keep approval as the default. Invalidate approvals after changes.
4. Define authenticated create, review, revise and discard operations with origin checks, rate limits and sanitized audit events. Reserve submission and daily-limit enforcement for separate approval.
5. Test ownership, evidence fidelity, duplicate races, expiry, revocation and failure rollback. Accept only after security review and hosted CI. No external side effects.

## Implemented offline contract
One preparation workflow per owner and source opportunity uses the unique tuple of user ID, source and source job ID as its natural idempotency key. Concurrent retries return the existing draft. A conflicting resume version or employer snapshot returns a conflict. Different IDs remain distinct even when titles and employers match. Cross-source identity resolution is deferred. Discarded drafts retain their key until source deletion or expiry cleanup.

The practice snapshot is fictional and independent of live availability. Catalog snapshots require a current synthetic internship, known employer and an approved fixture policy. Material contains selected claims and source spans, supported and missing requirements, uncertainty and an unsupported-requirements flag. Review and approval are separate sequence-checked actions. Changes return to draft. The limit is 50 retained drafts per user and 100 events per draft including decisions. No cover letter, browser action, submission or delivery exists.
