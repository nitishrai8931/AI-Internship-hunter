# Security

This foundation is intended for local development only. Keep it off public networks. Registration has rate limits and scoped database writes. Only active accounts can log in. PostgreSQL stores session digests. See [session security and failure behavior](docs/SESSIONS.md). Do not upload personal information or production credentials.

* Keep .env out of source control and shared folders. Use generated development credentials and a secret manager for later deployment. Avoid sharing full Compose configuration output.
* Only the web and API ports bind to host loopback. Keep API_ORIGIN under operator control. The status page never displays exception messages.
* The API uses hunter_app and a separate hunter_auth pool for login. Only bootstrap receives both privileged and runtime database credentials. Protect Docker access. See [database operations](database/MIGRATIONS.md) for role boundaries and peer recovery.
* Do not rely on local volumes for backups. Test restoration before storing valuable data.
* Report issues privately to the maintainer using a private security advisory when available. Include affected versions and sanitized reproduction steps. Exclude credentials, resumes and raw logs.

Before enabling external actions, require explicit permissions, approved sources, duplicate prevention and audit trails. Treat documents and job descriptions as untrusted input. Never bypass platform protections.

## Phase 2.3 registration

* Keep the API on loopback. The CSRF defense combines an exact origin allowlist, a required non-simple request header, JSON and rejection of cross-site fetches. The header is a public marker, not a credential. No CORS preflight permission is granted. Revisit the allowlist and use TLS before deployment.
* Uvicorn ignores forwarded IPs. The Redis sliding window uses the socket peer IP and Redis server time. NAT or Docker may group clients under one address. Configure trusted proxies explicitly before introducing a reverse proxy. Redis keys expire after 15 minutes. An uncertain timeout can consume an attempt but cannot create a user.
* Email uses a validated ASCII local part, IDNA domain, whitespace trimming and case normalization. No delivery or ownership check is performed. Passwords are never trimmed. Argon2id uses 64 MiB, three iterations and one lane. Two simultaneous hashes per process are allowed. Size workers accordingly.
* Audit records contain a generated request identifier, event, outcome, optional new user ID and fixed reason codes. Never log bodies, database parameters or credentials. Rejected requests use a separate audit transaction with a sanitized logging fallback. Success auditing is part of the registration transaction.
* Run tests/registration_stack.py only on an isolated Compose project using a temporary database named hunter_registration_test with its own Redis. It creates synthetic records and injects a temporary failing constraint. Never run it on the development volume. See the foundation workflow for the invocation.

## Phase 2.4

Keep the database connection private. The login pool is trusted to verify passwords using argon2-cffi before requesting session issuance or rehash. Its narrowly scoped functions can retrieve an individual verifier and issue sessions. Protect the separate credential, disable sensitive parameter logging and use TLS in production. Never expose either runtime credential to clients.

Require APP_ENV=production, AUTH_ORIGIN set to one exact HTTPS origin, and a TLS terminator before moving beyond loopback. Never log request bodies, cookies, CSRF headers, SQL parameters or verification material. On logout failure, retry after recovery. Closing the browser alone does not guarantee server-side revocation.


## Phase 2.5 verification and delivery

Verification tokens use 256 bits of randomness, expire after one hour and are consumed atomically. Verification records contain only digests. The outbox holds authenticated encrypted envelopes using a separate secret. The API does not receive the mailer database credential. The mailer can only claim and finish messages through restricted functions.

Never log verification tokens, delivery payloads or request bodies. Keep local captures private. Configure a secret manager, key rotation and recovery for encrypted queued messages before enabling a real provider. Real email delivery is not implemented or enabled. Set retention and deletion policies for verification records, audit events and outbox metadata before production. Retry and lease limits bound delivery attempts. Provider idempotency and operational abuse controls require review before launch.

## Operational requirements before real email or production

A real email provider requires explicit approval, a verified sending domain, restricted credentials, delivery idempotency keyed by outbox ID, bounded retries, bounce handling and redacted monitoring. Local capture is the only configured transport. Never send token-bearing links to logs or analytics. Review provider privacy and retention terms before enabling delivery.

Rotate the outbox encryption key with a versioned key strategy or drain and re-encrypt outstanding envelopes before retiring the old key. Keep keys in a managed secret store and test recovery. Define retention and deletion periods for verification digests, encrypted payloads, audit events and backups with an accountable operator. Purge expired payloads and review access to retained metadata.

Terminate HTTPS at a trusted boundary, require TLS to data stores, set production mode and one exact HTTPS origin. Trust forwarding headers only from explicitly configured proxy addresses and keep the API unreachable directly from untrusted networks. Validate client IP handling, secure cookies, origin checks and abuse limits through the actual proxy before launch.

The current token lifetime is one hour. Delivered or discarded outbox payloads are cleared by the delivery workflow. Expired queued payloads are cleared when the worker next claims work. Establish a scheduled cleanup job before production so an idle worker cannot leave expired ciphertext indefinitely. Proposed retention periods for verification metadata, audit events and backups must be approved by the data owner. Enforce deletion on a documented schedule and test restore and deletion together.

The local API currently ignores forwarding headers. A production proxy deployment needs an explicit allowlist of proxy addresses and a reviewed Uvicorn configuration, with network rules blocking direct access. Never trust arbitrary forwarded headers. Test spoofed headers, client IP attribution and secure cookie behavior through the real ingress.

## Phase 2.6 profile boundary

Profile reads and writes require a valid active session. Updates require the configured origin and session-bound CSRF header. Only the documented profile fields are accepted. Column grants exclude ownership and account fields, and forced RLS restricts rows to the transaction-local actor. Values are bound parameters. Audit records contain fixed event names and reason codes, never profile values. Profile responses use no-store caching. Keep profile bodies and URLs out of access and error logs.

## Phase 3.1 private resume intake

Only authenticated active users can upload or view their own metadata. Mutations require the existing origin and session-bound CSRF controls. A Redis sliding window limits each user to 10 attempts per 15 minutes. Four concurrent uploads per API process bound memory pressure. Limits are 10 MiB per file, 100 PDF pages, 1,000 DOCX entries and 50 MiB expanded DOCX data. Validation runs in a time- and resource-limited subprocess without application credentials. Unsupported active PDF content, encrypted files, unsafe archives and external relationships are rejected.

The private volume is outside the web root. Server-generated UUID keys are immutable and files have restricted permissions. The scanner verifies SHA-256 before submitting bytes to ClamAV. Only a successful scan marks a version clean. Scanner failures retry at most three times and never release files. The optional scanner receives a read-only volume and a restricted database credential. Keep scanner signatures current and restrict network access in production.

Enable local scanning with `docker compose --profile resume-scan up -d --build resume-scanner`. ClamAV needs network access to update signatures. Without the worker, uploads remain quarantined. The image is digest-pinned; review and update it and its signatures regularly.

Known failed uploads remove their newly created unreferenced object. Uncertain database outcomes preserve the object. `docker compose --profile resume-maintenance run --rm --no-deps resume-maintenance` performs a dry run against objects older than 24 hours. Review the result and a verified backup before explicitly adding `--apply`. Referenced objects and recent files are skipped. Do not expose the maintenance credential or volume. Plan coordinated retention, deletion and backup policies before production.

## Phase 3.2 parsing boundary

Only clean versions are eligible for parsing. The worker verifies object integrity and uses restricted database functions. Text blocks are forced-RLS protected and are not readable by the API or directly by the worker. The API returns processing status without extracted text or storage keys.

The parser sandbox has no network, a read-only root filesystem, dropped capabilities, no database credentials, a 512 MiB container memory limit and a PID limit of 32. Child processes have CPU, address-space, output and file limits and a 20-second timeout. Text is bounded to 200,000 characters and 2,000 blocks. The private exchange is shared between the worker and sandbox. Treat this shared filesystem and parser process isolation as a development boundary pending a per-job production threat review.

Enable local processing with docker compose --profile resume-scan --profile resume-parse up -d --build resume-scanner resume-parse-worker. Without the worker, clean documents remain pending. The worker expires derived blocks after 30 days during polling; monitor its availability and enforce retention independently in production. Protect and back up private volumes, including the exchange, and establish encryption, deletion and access policies before public use. Never log document text or allow document instructions to invoke tools.

## Phase 3.3 — private extraction

Only clean, completed parse results enter extraction. Document text is untrusted data and cannot invoke tools or external providers. The local deterministic extractor uses explicit section headings and an allowlist for technical skills. It excludes instruction-like lines where detected. Exact source spans are checked again by PostgreSQL before publication. A matching span establishes provenance, not factual truth or correct classification. Users must review drafts.

The hunter_extract role can execute only stage-specific claim and finish functions. The API receives owner-scoped read access to drafts and evidence, never direct access to raw text blocks. The explicit draft endpoint returns private excerpts to the authenticated owner with no-store caching. Do not log response bodies or document text. Leases and bounded attempts limit duplicate work and crash recovery. Parsed-block expiration also removes derived drafts and invalidates extraction leases.

The local worker does not send documents to external services. Production requires independently scheduled retention enforcement, encrypted storage and backups, reviewed deletion and access policies, resource monitoring and alerting. The parser's existing shared exchange and local storage remain development boundaries.

## Phase 3.4 — private matching

Matching accepts bounded user-supplied JSON, requires an active session and enforces origin and CSRF checks on creation. Redis limits requests to 20 per user per 15 minutes and fails closed on outages. The service processes descriptions locally without executing instructions or transmitting data externally.

Only recognized requirement labels, scores, suggestions and evidence references are stored. Match records are protected by forced RLS and cascade with their candidate draft. The API role cannot update or delete them. An advisory transaction lock serializes duplicate and quota checks. Each user may retain at most 100 matches. Review retention and deletion operations before production.

A source span proves provenance and cannot establish a qualification's truth. Negated or in-progress evidence is treated conservatively as uncertain. Scores measure recognized evidence coverage and cannot predict hiring outcomes. Do not log descriptions, private drafts or response bodies.

## Phase 3.5 — tailored drafts

Draft versions store only evidence identifiers. Database constraints validate ownership and a trigger rejects claims outside the source draft. Mutations require an active session, origin and CSRF checks and a Redis rate limit. Approval records a specific version and never edits the original resume or profile. Draft deletion cascades to versions and approvals.

Drafts expire after 30 days or when their source draft is deleted. Expired records are hidden by RLS and pruned on subsequent owner mutations. Production needs an independent scheduled purge and backup retention policy. Keep private responses and document contents out of logs. No external model or rendering service is enabled.

## Discovery boundary
Only the synthetic adapter is enabled. Its offline registry entry must match the database policy before ingestion. Fixtures use reserved invalid URLs. The per-instance limit is for serial fixture tests only. Shared provider quotas require coordinated enforcement before network access. Treat all listing text as untrusted plain text. Never pass it to a shell, HTML renderer or instruction channel. Keep user data out of shared listings.

## Offline ingestion
No HTTP client, DNS lookup, live credentials or provider activation. Response envelopes simulate DNS answers, connected peer, elapsed time and bytes. Fixture validation rejects redirects, nonpublic addresses, peer changes and invalid JSON. This does not enforce live network policy. Require isolated egress, TLS hostname validation, pinned resolution, streamed limits and secret management before enabling network access. Only synthetic rows are writable by the NOLOGIN hunter_ingest role. No API permission to read attempts.

## Offline board worker
The opt-in discovery-worker accepts a single synthetic board envelope on stdin and emits bounded normalized fixture JSON on stdout. Keep build output separate. It runs without database access, secrets, persistent storage or IP networking. Only the restricted ingestion transaction writes rows. The boundary test uses an ephemeral certificate and a Unix socket pair with a fixed fixtures.invalid hostname. DNS and real network destinations are entirely disabled. Live transport requires separate deployment controls and authorization. The read-only ranking route stores no results and accepts no evidence from the caller.

## Personalized discovery
Settings and history enforce owner RLS. Requests use authenticated session identity and the discovery budget of 120 requests per 15 minutes per user. Mutation bodies are capped at 8 KiB. Changes record event names and request IDs without filters. Never log leases, private query parameters or payloads. Remove query strings from proxy logs before deployment.

The offline scheduler uses a restricted role with claim and completion functions and synthetic-only catalog reads. No provider calls are possible in its search path. A changed authorization policy cancels the execution. A local catalog read consumes zero provider requests. Ingestion retains its separate shared quota. Production login provisioning, continuous supervision and monitoring export remain pending.

## Scheduler operations
The hunter_scheduler login has a separate random password, no inherited role privileges and permission to assume only hunter_schedule. Each database transaction sets the local role. Do not grant the worker direct access to user records or resume text. Credentials belong only to the worker and bootstrap environment. The worker has no provider client. Logs rotate at two 1 MB files and contain aggregate data and fixed event codes. Keep Docker access restricted.

Check the local heartbeat every 30 seconds during healthy operation. Alert at 20 due searches, one expired lease, one exhausted job in an hour, one stale listing, 30 requests per minute or a day without fresh ingestion. A missing feed is expected offline. Database errors identify cleanup or execution and flag three consecutive failures. The restart policy permits three failure restarts. Startup and shutdown events are local. External heartbeat and crash-loop monitoring remain unconfigured.

## Application preparation boundary
Active sessions, origin and CSRF validation, an 8 KiB body limit and a per-user budget of 90 requests per 15 minutes protect private preparation. Runtime database access is owner-scoped and append-only. The API locks per owner using the tailoring lock. The database checks history transitions, sequence order and content equality across decisions. Only the API builds evidence material. Never expose direct database access to users.

A revision accepts only distinct references from the approved source version. Unsupported free text is rejected. Raw opportunity descriptions are excluded from generation. The listing fingerprint detects payload changes. Reads revalidate current eligibility and can report invalidated without writing. A failing review or revision persists invalidation. Historical approvals document past decisions only. Review state cannot authorize network activity. Keep resume-derived history and request bodies out of logs and analytics.
