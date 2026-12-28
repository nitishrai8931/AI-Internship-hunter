# Phase 4 — Authorized job discovery

## Scope

The roadmap calls for authorized job-source integrations, search and filtering, deduplication, compatibility scoring and scheduled discovery. Application submission and outreach belong to later phases. Implementation requires approval.

## Proposed milestones

1. Define a source adapter contract and source authorization registry. Start with synthetic fixtures and one separately approved official API or permitted feed. Record terms, rate limits, attribution and retention requirements.
2. Add normalized job and source records with stable source IDs, timestamps, location, work mode, salary where supplied and expiration status. Use composite uniqueness and migrations rehearsed against restored data.
3. Implement authenticated search and filters for job type, location, work mode, skills and experience. Bound query sizes and apply owner-scoped preferences and RLS where appropriate.
4. Deduplicate source IDs and cautiously identify cross-source duplicates. Preserve provenance and distinguish expired listings from unavailable sources.
5. Reuse evidence-grounded matching with versioned explanations. Scores describe evidence coverage and do not predict hiring.
6. Schedule bounded, idempotent background discovery with leases, retry limits, source rate limits and sanitized operational metrics.

## Security and privacy

Use only authorized sources and documented access methods. Never bypass authentication, CAPTCHA or platform restrictions. Treat listings as untrusted input. Restrict outbound destinations and prevent SSRF, avoid logging personal data and keep credentials in a secret store. Obtain approval before integrating any provider.

## Verification

Test synthetic source contracts, duplicate and expired listings, filters, scoring consistency, ownership, outages, retries, scheduling and rate limits. Rehearse migrations and restore tests, run regression and security scans, and verify hosted CI. No automated applications or production deployment are included.

## Risks

Source terms and availability vary. Missing salary, dates and ambiguous descriptions require explicit unknown states. Production scheduling needs monitoring, retention and operational controls.

## Phase 4.1 checkpoint
The offline registry in services/api/discovery.py records the synthetic source policy. The adapter labels all six fixtures, leaves absent fields unknown and never contacts a provider. Exact source IDs drive upserts. Matching company, title and application URL across sources only flags a possible duplicate. See [Phase 4.2](PHASE_4_2_PLAN.md).

## Phase 4.2 offline checkpoint
Explicit expiry takes priority. Missing availability evidence stays unknown. Synthetic observations with a future expiry are active for up to 24 hours after verification, then stale. Failures preserve previous listings. Each batch processes at most five pages under a transaction lock. Three consecutive unsuccessful attempts trigger a one-hour cooldown. Retry-After can extend this. No autonomous retry worker. See [Phase 4.3](PHASE_4_3_PLAN.md).

## Phase 4.3
Relevance version 1 evaluates the latest 50 eligible internships and up to 500 private evidence rows. Phase 3 match scores contribute 80 percent and known exact preferences share 20 percent. Without comparable preferences the evidence score stands alone. Without recognized requirements the score is null. Missing preferences remain unknown. Equal scores sort by ID. Identical requirement text is evaluated once per request. Vocabulary, extraction quality and bounded coverage limit recall. Scores do not predict hiring. The operational snapshot reports successful and failed observations, retry time and rolling requests against the source quota. No schema changes were needed.

## Phase 4.4 offline checkpoint
Relevance version 2 filters to the latest 200 eligible rows in stable verification and ID order, evaluates up to 500 private evidence references and returns pages of 20. Known choices share 20 percent of the pre-freshness score, with evidence providing 80 percent. Without comparable choices evidence alone supplies the base. Freshness contributes five percent of the final score, declining over 24 hours. Unknown qualification scores remain null. This bounded window may omit older matches. Scores measure evidence coverage and preferences, not hiring probability.

Each user can store ten searches. The scheduler module exposes tick(engine) and serve(engine, stop, interval). Supply a dedicated supervisor identity permitted to assume only hunter_schedule. No daemon is started by default. Each tick claims one due search for 60 seconds. A slot allows three attempts, with a one-minute retry delay. The scheduler limits new slots to ten per user in a rolling hour. It counts a bounded offline result page and stores no listing content. Restricted operator queries expose aggregate status, lease age, retries, availability, delays and quota use. No notification or submission is triggered.

## Phase 4.5 acceptance review
The offline scheduler uses a dedicated restricted login and bounded maintenance. Skills-first retrieval uses up to 16 distinct verified technical skill labels to prioritize exact required skill overlap before recency and stable ID, still capped at 200. Relevance-2 explanations remain unchanged. See [offline acceptance and open conditions](PHASE_4_ACCEPTANCE.md). Live discovery remains unavailable.
