# Progress

## 2026-12-13 — Phase 1 complete

AI Internship Hunter now provides the local web, API and data services for a future internship search and application assistant.

Initialized Git on main at P:\ai-internship-hunter. The original Codex workspace also contains the sources. Use P: as the primary checkout. The copies do not sync automatically.

Implemented project structure, engineering guidance, local environment generation, service Dockerfiles, Compose, health endpoints, responsive system status, automated checks and a GitHub Actions workflow. MIT is the proposed open-source license. Confirm before publishing.

### Observed results

* Python 3.13.17, Node 26.15.0. Ruff, ESLint and TypeScript checks passed. Next.js 16.5.1 production build passed. Two Vitest tests and five pytest tests passed including live integration.
* Native Windows test processes used PostgreSQL 17.12 and a checksum-verified Windows Redis 8.12.2 port with random credentials on loopback. SQL SELECT 1 and Redis PING passed. GET /live and /health succeeded. The standalone Next.js server returned HTTP 200 for the status page and CSS.
* Stopping PostgreSQL caused HTTP 503 with Redis still healthy. The status page showed a disruption. Test processes were stopped. Temporary native tools and test clusters remain under ignored .venv on P:.

### Docker verification completed

The initial WSL registration and Docker daemon issues were resolved. Docker Desktop on WSL 2 validated Compose, built the application images and started all four containers. All became healthy with zero restarts during testing. The final documentation check confirmed all four were still running and healthy.

| Component | Observed result |
| --- | --- |
| Next.js 16.5.1, TypeScript and Tailwind CSS | HTTP 200 for the status page and CSS/JS assets. The web container received HTTP 200 from the internal API health route. |
| FastAPI on Python 3.13 | `/live`, `/health` and `/docs` returned HTTP 200. Both dependency probes reported `ok`. |
| PostgreSQL 17.12 | SQLAlchemy and psycopg connectivity passed. Direct `SELECT 1` returned 1. |
| Redis 7.4.12 | Authenticated `PING` returned `PONG`. An unauthenticated request was rejected. |

### PostgreSQL initialization warnings

1. **No usable system locales were found.** No startup failure occurred. The database reported UTF8 and `en_US.utf8` for collation and character classification. Validate locale availability, sorting and case behavior on the production image before loading user data.
2. **Trust authentication for local connections.** Socket and loopback connections inside the database container bypass password checks. Network clients use SCRAM-SHA-256. Restrict local access, replace trust rules with appropriate authentication and provision separate runtime, migration and administrator roles before production.

### Security review

The initial audit covered 48 Git-eligible files. No embedded secrets were detected. Git excluded the local environment file, and the example contained empty password fields. No files were staged and there was no commit history at review time. Repeat the scan when the candidate files change.

### Reproduce locally

From the repository root in PowerShell, run `python scripts/init-env.py` only if `.env` is absent. Run `docker compose up --build -d --wait`, then `docker compose ps` and `Invoke-RestMethod http://127.0.0.1:8000/health`. Check the page on port 3000. Follow the [development checks](README.md#development-checks) for pytest, Ruff, Vitest, linting and the frontend build.

Hosted CI, interactive browser checks and persistence across container recreation remain unverified.

### Next milestone — Phase 2, Authentication and User Profiles

Planned work includes Alembic migrations, database roles, registration, login, secure sessions, profile editing and authorization tests for user isolation. Phase 2 has not started.

## 2026-12-14 - Phase 2.1 database foundation

Branched from the synchronized Phase 1 commit. Verified the logical dump by restoring into a temporary PostgreSQL 17 cluster and comparing the zero-table baseline. Preserved the original cluster and named volume. Replaced local trust with mapped peer administration and SCRAM. Tested peer access and authenticated SQL health checks.

Provisioned a non-login owner, restricted migrator and runtime login. Alembic reached 0001_foundation, a repeat upgrade succeeded and alembic check found no drift. Only migration metadata was added. Restricted login failed table creation, alteration, deletion, role and database creation and owner escalation in rehearsal. RLS concealed the test row. The live SQL probe rolled back. Seven backend tests and Ruff passed. All four long-running services passed health checks without a frontend rebuild.

See [database operations](database/MIGRATIONS.md). Identity tables and authentication are deferred. Keep the unrelated untracked application out of staging.

## 2026-12-14 - Phase 2.2 identity schema

Committed Phase 2.1 locally as ddfbf72. Verified the pre-2.2 backup by restoring the roles and database with a matching bootstrap administrator. The initial restore using a different bootstrap administrator failed grantor validation. See database/MIGRATIONS.md for the successful procedure.

On an isolated PostgreSQL 17 cluster, upgrade, downgrade, re-upgrade and drift checks passed. Synthetic identity fixtures verified case-insensitive uniqueness, all three foreign keys, deletion behavior, session lifetime, restricted columns, append-only audit permissions and transaction-scoped isolation. Added the probe to CI. Hosted execution remains unverified.

Applied 0002_identity on the unchanged cluster. All four tables are empty, owned by hunter_owner and force row security. No Alembic drift. All seven backend regression tests passed before and after upgrade. Ruff passed, all four services healthy. No account workflows or frontend changes. Phase 2.2 remains uncommitted.

## 2026-12-14 - Phase 2.3 registration

Phase 2.2 was reviewed, scanned and committed locally as a97494b. The pre-2.3 backup restored successfully with matching checksums, row counts, policies and revision. Rehearsed 0003_registration upgrade, downgrade and re-upgrade before applying to the existing volume. Alembic reported no drift. All four tables retained forced RLS. No test accounts or sessions were created on the persistent database.

POST /api/v1/auth/register enforces validation, bounded Argon2id, origin and custom-header CSRF checks, and an atomic Redis rolling window. Registration uses a restricted function with a generated transaction-local actor. Concurrent duplicates returned the same 202 and created one user and profile. A forced profile failure rolled back the user insert. The first Redis outage test timed out. After disabling retries and bounding the check, the real outage returned 503 in about three seconds and created no account. Scoped the earlier isolation probe to its own fixtures and verified it alongside registration records.

All 23 backend tests, Ruff and pip check passed. The disposable stack verified limits, rollback, audit sanitization, forced RLS, digest verification and context restoration. Live health and OpenAPI checks passed. All four services healthy. Hosted CI not run. No login, session creation or frontend work. Phase 2.1 (ddfbf72), Phase 2.2 (a97494b) and Phase 2.3 are verified locally on codex/phase-2-authentication. Phase 1 remains on main. Phase 2.4 is pending approval.

## 2026-12-15 - Phase 2.4 login and secure sessions

Started from 61608a6 on codex/phase-2-authentication. Implemented login, logout and current-user endpoints, a transaction-scoped authentication dependency, active-account gating, shared bounded Argon2id work, sliding IP and normalized account limits, origin and CSRF checks, cookie rotation, session expiry and revocation, and sanitized audit events. New registrations still require separate activation. No account activation or UI work was added.

Verified a logical backup by restore before applying 0004_sessions. Rehearsed upgrade, downgrade and upgrade in isolation. The same persistent cluster and volume remain in use. No drift, no test users, profiles or sessions, forced RLS on all four tables and hunter_app runtime verified. All four application containers healthy. Bootstrap and migration jobs exited zero.

The first session run exposed a four-lane Argon2id compatibility issue. Both one- and four-lane profiles now pass. Removed an unnecessary database retry on login failure. Final isolated outage checks returned 503 for Redis login (3.03 s), PostgreSQL login (4.00 s) and PostgreSQL current-user lookup (8.02 s). Scoped log scan found no matching sensitive patterns.

Final integration-enabled pytest 39 passed, 0 failed, 0 skipped. Ruff and pip check passed. Isolated registration, session lifecycle, security and SQL isolation probes passed. Frontend Vitest 2 passed, ESLint, TypeScript and production build passed. See docs/SESSIONS.md for the contract, test isolation and deployment limitations.

The prior hosted Foundation workflow succeeded on Phase 2.3 with two conditional integration skips. Hosted CI has not run for these uncommitted changes. Retain the GitHub Actions runtime deprecation, unsupported ESLint 9, previously queued Cursor suite and missing dedicated vulnerability and secret scanning workflows for maintenance. Phase 2.5 has not started. Await approval for commit, push or further work.

## Phase 2.4 security corrections

HIGH-01 replaces the custom proof with bounded Argon2id verification and conditional rehash through a separate login role. HIGH-02 revokes outstanding sessions atomically on suspension or disablement. MEDIUM-03 limits transaction identity to successful validation.

Isolated verification passed with 41 backend tests, registration and session suites, database privilege and isolation probes, Ruff and Alembic consistency. A populated upgrade from 0004_sessions to 0005_auth_hardening preserved the active session and revoked suspended and disabled sessions. The working database remains on 0004 pending a verified backup and coordinated local upgrade. No deployment or hosted verification.

Remaining security work includes shared-IP throttling and account lockout abuse, concurrent cookie replacement semantics, denied-event volume and retention, timing and outage latency, and trusted proxy and HTTPS configuration. The login pool is a trusted boundary for verifier access and issuance. Transaction-local settings depend on trusted application SQL. Activation and email verification, hosted session coverage and dedicated security scans remain outstanding.

## Controlled local upgrade and rollback

A complete logical backup of 0004_sessions was restored and verified in a network-isolated PostgreSQL container. The backup, schema, role definitions without passwords, checksum and baseline counts are in the ignored .venv/backups/pre-0005-20261227-204019 directory. Treat the dump as sensitive.

The local upgrade to 0005_auth_hardening succeeded and schema consistency passed. Baseline and post-upgrade counts were zero for users, profiles, sessions and events. All four services started healthy. The isolated backend suite passed 41 tests, and isolated RLS, permission, migration and session checks passed. Registration checks passed separately.

A combined registration/session workflow rehearsal failed with HTTP 429 because both suites shared rate-limit counters. Following the rollback requirement, the API and web containers were stopped. The verified backup was restored as the working hunter database at 0004_sessions and its baseline counts were confirmed. The migrated database is retained as hunter_hold_0005 with connections disabled. No existing volume was deleted. The attempted shared-stack CI addition was reverted.

Do not restart the API or run Compose migrations until the isolated workflow is corrected and the upgrade is approved again. The current application code expects 0005. Next steps are to run session checks on a separate disposable stack, finish lint, type, dependency and secret checks, and review the outstanding production security items above. No commit, push or production deployment was performed.

## Phase 2.4 — isolated verification and local migration completed

Registration and session checks now use separate Compose projects with independent Redis and tmpfs PostgreSQL storage. The Foundation workflow runs the suites in separate projects and includes the integration-enabled backend suite. Both suites passed separately and concurrently, including intentional rate-limit assertions. No limiter settings were weakened.

Verification passed with 41 backend tests, 2 frontend tests, Ruff, ESLint, TypeScript, pip check, database permission and RLS probes, Alembic consistency, and local workflow YAML and Bash syntax validation. Backend dependency audit reported no known vulnerabilities. npm audit reported zero vulnerabilities. Scoped secret-signature and configured-secret comparisons found no matches in Git candidates. Hosted workflow execution remains pending.

The existing logical backup checksum and restore were verified in isolation. The restored database upgraded successfully before the working database was re-migrated to 0005_auth_hardening. Users, profiles and sessions remained at zero. The live unauthorized endpoint check added one expected security audit event. The existing hunter_hold_0005 database remains preserved with connections disabled. All four local services are healthy. Health, OpenAPI, unauthorized access, runtime roles and Redis connectivity passed. Full registration and session lifecycle checks used disposable environments.

Remaining production work includes HTTPS and trusted proxy configuration, account activation and email verification, audit retention and volume controls, timing and outage latency review, shared-IP and account lockout abuse mitigation, concurrent cookie replacement review, and dedicated security scanning workflows. The login role and transaction-local identity settings remain trusted application boundaries. Hosted CI and production deployment have not been verified. No commit, push, frontend source change or Phase 2.5 work was performed.

## Phase 2.4 stable checkpoint

Commit 719513b1223ea1334aadb31a8aef30787228c3f7 was pushed to codex/phase-2-authentication. Hosted [Foundation run 52143394918](https://github.com/nitishrai8931/AI-Internship-hunter/actions/runs/52143394918) completed successfully. The verify job passed backend and frontend checks and isolated Compose integration. GitHub reported Node.js 20 action runtime deprecation warnings for checkout, setup-python and setup-node.

The working database is at 0005_auth_hardening. API, web, PostgreSQL and Redis were healthy. The preserved recovery database remains disabled. Main remains at fbe04ddfdbae150dbde7cd14cb9aeee81d05eba1.

The proposed [Phase 2.5 plan](docs/PHASE_2_5_PLAN.md) covers account activation and verification. Production infrastructure and broader security operations remain separately scheduled. Implementation awaits approval.


## Phase 2.5 — local implementation

Created the dedicated codex/phase-2.5-email-verification branch from the verified Phase 2.4 checkpoint. Added pending-account verification, resend and confirmation endpoints, single-use token digests, encrypted delivery outbox and a restricted local capture worker. Existing active accounts remain compatible. Real delivery and frontend UI are not enabled.

Verified backup restoration and a populated isolated migration with active, pending, suspended and disabled accounts. Applied 0006_email_verification locally. Baseline counts remained unchanged and forced RLS is enabled on the new tables. The existing recovery database and volumes were preserved.

47 backend tests and 2 frontend tests passed. Isolated registration, sessions, verification, concurrent redemption, expiry, resend limits, local capture, retry and permission checks passed. Ruff, ESLint, TypeScript, Alembic consistency and workflow syntax checks passed. Dependency audits reported no known vulnerabilities after updating the new cryptography dependency. Scoped secret scans found no matches. All four local services are healthy.

Hosted Phase 2.5 CI has not run. Production HTTPS, trusted proxy configuration, provider approval and idempotency, key rotation, retention and distributed abuse mitigation remain outstanding. No real emails were sent. No commit, push or production deployment was performed. Await approval before committing.

## Phase 2.5 hosted checkpoint and Phase 2 review

Implementation commit 4bcce4489936a3a598101e590e711e789162bd29 was pushed to codex/phase-2.5-email-verification. [Foundation run 52152067663](https://github.com/nitishrai8931/AI-Internship-hunter/actions/runs/52152067663) succeeded. Backend, frontend, isolated database and integration checks passed. A scoped hosted-log scan found no matching credential, token, private-key or encrypted-payload signatures. Main remains at fbe04ddfdbae150dbde7cd14cb9aeee81d05eba1.

The working database is at 0006_email_verification. All four local services are healthy and the recovery database remains preserved. Phase 2 registration, login, verification, sessions, models, migrations and authorization boundaries are implemented and tested. Profile creation and storage exist, but protected profile read/update management endpoints are still missing. Phase 2 is therefore not fully complete against AGENTS.md. Real email delivery also requires approved provider configuration.

GitHub warned that checkout v4, setup-python v5 and setup-node v4 declare Node 20. GitHub runs them on Node 24. The latest official release manifests checked were checkout v7.0.1, setup-python v7.1.0 and setup-node v7.2.0, all using node24. Plan a separate maintenance change to review release notes, pin verified release SHAs, check runner compatibility and rerun hosted CI. Do not opt back into Node 20. See [GitHub guidance](https://github.blog/changelog/2025-09-19-deprecation-of-node-20-on-github-actions-runners/).

Operational security requirements are recorded in SECURITY.md. The proposed [Phase 3 plan](docs/PHASE_3_PLAN.md) follows the resume intelligence roadmap. Complete the profile management gap and obtain approval before beginning Phase 3.

## Phase 2.6 — secure profile management and Phase 2 closure

Implementation d7f1e5b31fa0806b9f1de53600cc69a01abf9f16 adds authenticated profile retrieval and partial updates. The API validates an explicit field allowlist, enforces CSRF and origin checks on updates, uses transaction-local identity and existing RLS, and records sanitized audit events. Ownership, account status, roles and credentials cannot be updated through this API. Concurrent disjoint patches preserve each other's fields. Updates to the same field use the last committed write.

The existing profile table and column-level grants already support these operations. No migration was required. The working database remains at 0006_email_verification. All four local services were healthy. No frontend changes or real emails were made.

Local verification passed 68 integration-enabled backend tests, 2 frontend tests, Ruff, ESLint, TypeScript, Alembic consistency, isolated registration/session/verification/profile suites, and scoped secret and dependency checks. Backend dependency audit found no known vulnerabilities and npm audit reported zero. [Foundation run 52155198653](https://github.com/nitishrai8931/AI-Internship-hunter/actions/runs/52155198653) passed for the implementation commit. Node 20 action deprecation warnings remain.

The original Phase 2 requirements for registration, login, profile management, secure sessions, migrations and authorization are implemented and verified for local development. Production HTTPS, trusted ingress, real email delivery approval, operational retention, key rotation and distributed abuse controls remain outstanding. Dedicated security scanning and action runtime upgrades remain maintenance work. Phase 3 implementation has not started. See the [Phase 3 plan](docs/PHASE_3_PLAN.md) and [Phase 3.1 intake plan](docs/PHASE_3_1_PLAN.md).

## Future UI direction

When frontend UI development resumes, explore a professional 3D interface with accessible, responsive and performance-conscious interactions. This is a future design preference; no UI implementation is scheduled here.

## Phase 3.1 — secure resume intake

Implemented authenticated PDF/DOCX intake and owner-only paginated metadata endpoints. Uploads require origin and session-bound CSRF checks. The private local adapter uses random immutable keys, SHA-256 integrity checks, quarantine and bounded validation. Redis limits uploads to 10 per user per 15 minutes. PostgreSQL serializes quota checks, enforcing 20 versions and 100 MiB per user.

Revision 0007_resume_intake adds forced-RLS resume and version tables, restricted creation and scanning functions, and a separate scanner role. A verified logical backup was restored and upgraded with synthetic users, profiles and sessions before the working upgrade. Working baseline counts remained unchanged at zero users, profiles, sessions and verifications and one audit event. Existing volumes and recovery databases were preserved.

The isolated real ClamAV test passed clean and harmless antivirus-test-signature detection. The restricted scanner service started successfully. Scanner outages leave files quarantined; retries are bounded to three attempts. A dry-run orphan reconciliation tool is available for uncertain storage/database outcomes. The default local stack leaves scanning opt-in.

Verification passed 85 integration-enabled backend tests, 2 frontend tests, Ruff, ESLint, TypeScript, Alembic consistency, isolated authentication/profile/upload suites and dependency audits. All four existing local services were healthy. Scoped staged secret and artifact checks passed.

At the Phase 3.1 checkpoint, Phase 3.2 remained unimplemented. The [parsing plan](docs/PHASE_3_2_PLAN.md) covers bounded text extraction and source references. Production storage encryption, scanner signature operations, retention, quotas and deployment isolation require operational review before public use.

## Phase 3.1 — hosted verification

Implementation b657e0fbc5b5471f3cf5cf7c3bf8775a185abc98 and documentation bcac6fbe1fe9a060e76bc91ec93f371b5a37d6cd are published on codex/phase-3.1-resume-upload. The first [Foundation run](https://github.com/nitishrai8931/AI-Internship-hunter/actions/runs/52160518860) passed. Follow-up 384e17ed92def7a3d1a7c12c15da966dac70f39b adds real hosted ClamAV verification, dependency audits, TypeScript and tracked-file secret checks.

[Foundation run 52161303382](https://github.com/nitishrai8931/AI-Internship-hunter/actions/runs/52161303382) passed backend and frontend checks, isolated migrations, upload and ownership integration, real ClamAV clean and test-signature detection, dependency audits and secret checks. Hosted logs had no matching credential signatures. Node 20 action deprecation warnings remain.

The working database remains at 0007_resume_intake and the four existing services are healthy. Scanning is opt-in locally and unscanned uploads remain quarantined. Phase 3.2 is ready for a separately approved implementation. Production parser isolation, retention, signature operations and private storage deployment still require review.

## Phase 3.2 — secure resume parsing

Implemented clean-only PDF and DOCX parsing with page, paragraph and table references. Private text blocks are linked to versioned parse jobs. The API exposes sanitized parse status only. PDF layout fidelity and OCR are outside this milestone.

A restricted worker claims durable jobs with leases, verifies SHA-256 and retries transient failures up to three times. A credential-free, network-disabled container runs bounded parser subprocesses. Completed and partial text expires after 30 days when the worker runs. The shared exchange and local storage require further production isolation and encryption review.

The verified working backup was restored and upgraded with synthetic accounts, sessions and resumes before applying 0008_resume_parsing locally. Baseline counts were preserved. Alembic consistency passed and all four existing services remained healthy.

Local verification passed 95 integration-enabled backend tests, 2 frontend tests, Ruff, ESLint, TypeScript, dependency and scoped secret checks. Real ClamAV, private parsing, cross-user RLS, lease recovery and sandbox configuration checks passed in isolation. The hosted [Foundation run](https://github.com/nitishrai8931/AI-Internship-hunter/actions/runs/52164884869) passed for implementation cc1e94013ef60d18749440da2babeabf82b9fee6. Hosted logs had zero credential-signature matches. Node 20 action deprecation warnings remain.

The next proposed milestone is [Phase 3.3](docs/PHASE_3_3_PLAN.md). No extraction, matching or frontend implementation has started.

## Phase 3.3 — evidence-grounded resume extraction

Implemented deterministic, local extraction for technical skills, education, work experience, internships, certifications and projects. Each claim points to an exact source-block span and preserves page, paragraph and table references. Missing categories and uncertain categories are explicit. Drafts require review and never update the user's profile automatically.

Revision 0009_resume_extraction adds versioned jobs, private drafts, claims and evidence with forced RLS and composite ownership constraints. The separate hunter_extract role uses only claim and finish functions. Workers use 120-second leases, at most three attempts and atomic publication. Only completed clean parses are eligible. The extraction worker is opt-in through the resume-extract Compose profile.

A checksum-verified logical backup was restored and a populated synthetic upgrade rehearsed before the working migration. Baseline counts were unchanged at 0009. Existing volumes and recovery databases were preserved. API, web, PostgreSQL and Redis were healthy; the extraction worker started.

Local verification passed 101 backend tests, 2 frontend tests, Ruff, ESLint, TypeScript, Alembic consistency, isolated extraction integration and scoped secret checks. Python and npm dependency audits reported no known vulnerabilities. Synthetic fixtures cover exact spans, unsupported claims, instruction-like text, cross-user access, concurrent claims, lease recovery, retry exhaustion and retention. Deterministic extraction has limited heading and skill coverage and needs human review.

Hosted [Foundation run 52168810415](https://github.com/nitishrai8931/AI-Internship-hunter/actions/runs/52168810415) passed for implementation ce49472877025e514c94d116d1c8a6af5f205ff0. Hosted extraction integration passed, and the scoped log scan found zero credential signatures. The hosted backend summaries were 98 passed and 3 skipped in one stack, and 101 passed in the integration-enabled stack. Node 20 action deprecation warnings remain. Phase 3.4 is planned only.

## Phase 3.4 — evidence-grounded matching

Implemented deterministic, private resume matching and context-specific improvement suggestions. The protected profile-draft, matches and improvements endpoints reuse the verified extraction draft. Matching never changes a resume or user profile. Job descriptions are processed locally and are not stored. A normalized requirements fingerprint makes repeated submissions idempotent.

Revision 0010_resume_matches adds immutable, owner-scoped match records with forced RLS and composite draft ownership. A verified backup was restored and a populated upgrade rehearsed before the working migration. Baseline counts were preserved. API, web, PostgreSQL and Redis remained healthy.

Local verification passed 107 integration-enabled backend tests, 2 frontend tests, Ruff, ESLint, TypeScript, Alembic consistency, dependency and scoped secret scans. Isolated tests covered evidence, cross-owner references, CSRF, concurrent duplicates, rate limits and failure handling. An initial cached-result UUID deserialization failure was corrected and the integration suite rerun. Deterministic coverage is limited to recognized terms and requires review.

Hosted [Foundation run 52176306979](https://github.com/nitishrai8931/AI-Internship-hunter/actions/runs/52176306979) passed for implementation 8d69de7f5f05335acd4dce32b9b71845e7b4f7de. Matching integration passed and the scoped hosted-log scan found no credential signatures. Node 20 action deprecation warnings remain. Phase 3.5 awaits approval.

## Phase 3.5 — reviewed resume generation

Implemented deterministic job-specific drafts from private evidence and match results. Versions contain selected evidence IDs, with explicit approval and owner-scoped deletion. Comparison uses extracted claims rather than original file formatting. No original resume or profile is overwritten. Quality checks provide heuristic coverage, completeness, organization, evidence and readability guidance.

Migration 0011_resume_drafts was rehearsed on a restored populated database before local application. The isolated integration suite verified ownership, CSRF, idempotency, versioning, approval and deletion. Local checks passed 109 backend and 2 frontend tests, Ruff, ESLint, TypeScript, Alembic consistency and dependency and scoped secret scans. The hosted [implementation push](https://github.com/nitishrai8931/AI-Internship-hunter/actions/runs/52338833863) and [PR checks](https://github.com/nitishrai8931/AI-Internship-hunter/actions/runs/52338868665) passed. The implementation commit is 19c5eae31297cc6ee35514835cc817e8bc910300. PR 3 merged with history preserved at 5ade02dc314c42f7b271648ec78113d49fbf66c2.

Phase 3 roadmap capabilities are implemented for local development. PDF/DOCX export is deferred because the roadmap does not explicitly require export. Local model assistance remains disabled. Production encryption, retention operations, monitoring and deployment security remain outstanding.

The [main merge verification](https://github.com/nitishrai8931/AI-Internship-hunter/actions/runs/52340457751) passed for 5ade02dc314c42f7b271648ec78113d49fbf66c2. Phase 4 job discovery is planned only and awaits approval.

## Phase 4.1 - offline discovery
The typed source registry, six synthetic internships and shared listing storage are implemented. No external access or user-facing listings are enabled. The restored backup and populated 0011 upgrade passed. Users, resumes, candidate drafts and matches each retained two rows in rehearsal. Working baseline counts were unchanged at 0012_job_discovery_foundation. Local Docker verification passed 114 backend tests and the rollback-only discovery check. Two frontend tests, Ruff, ESLint, TypeScript and dependency audits passed. All four core services remained healthy.

Initial hosted registration checks caught the schema-wide forced RLS requirement on the new shared tables. Revision 0013_catalog_rls adds explicit shared read and owner management policies. Restore, rehearsal, registration, discovery and local schema checks passed with the original assertions intact.

## Phase 4.2 offline ingestion and search
Implemented fixture-only response validation, atomic batch upserts with a durable attempt ledger, quotas and authenticated empty-by-default internship search. Verified backup restoration, populated rehearsal, 0014_job_ingestion, unchanged working counts, Alembic consistency and four healthy services. Docker passed 126 backend tests before four additional transport tests were added. All 16 transport tests passed separately. Two frontend tests, lint, type checking and dependency audits passed. Live provider access is blocked pending approval and infrastructure review.

## Phase 4.3 offline internship ranking
Implemented isolated synthetic board processing, enhanced filters, read-only evidence ranking and aggregate monitoring. Verified worker network isolation, local TLS hostname rejection, redirect and response limits, conflict rollback, role restrictions and session ownership. Build the worker before piping its output into ingestion. Mixed build output was rejected during rehearsal and the clean retry succeeded after cooldown. First page over 1,000 added fixtures took 10 ms locally. Docker passed 132 backend tests, two frontend tests, lint, type checking, dependency audits and Alembic checks at unchanged 0014_job_ingestion. Live sources remain disabled.

## Phase 4.4 personalized discovery
Added owner-scoped saved searches, separate preferences, relevance v2, offline scheduler ticks and aggregate monitoring. Verified checksum and isolated backup restoration. The populated upgrade preserved two users, two resumes, two drafts, one match and four listings. Working counts were unchanged at 0015_personalized_discovery. Alembic consistency and four core service checks passed.

Local Docker verification passed 133 backend tests, isolated CRUD, CSRF, ownership, quotas, revocation, lease recovery, cancellation and ingestion rollback checks. Two frontend tests, lint, TypeScript and dependency audits passed. A synthetic best match at position 81 ranked first. Continuous supervision and live discovery are disabled. See the Phase 4.5 plan for remaining acceptance work.

## Phase 4.5 offline readiness
Verified backup checksum, restoration and populated upgrade before applying 0016_discovery_operations. Working counts were unchanged. The dedicated scheduler passed login, concurrent claim, cancellation, startup, restart, shutdown and database connection recovery checks in disposable environments. Maintenance passed outage protection, bounded cleanup, idempotency and suspension checks. Local verification passed 135 backend tests, two frontend tests, Ruff, ESLint, TypeScript, Alembic consistency and dependency audits. See [acceptance](docs/PHASE_4_ACCEPTANCE.md) for benchmarks and outstanding live access, security and operations work. The scheduler is off by default. No provider activation or application automation.

## Phase 5.1 private application preparation
Implemented offline application drafts, approved tailored-version selection, evidence-only revisions, mandatory review, explicit approval, discard and immutable event history. Verified the checksum and isolated backup restore. The populated 0017_application_drafts upgrade preserved two users, two resumes, two candidate drafts, one match, four listings and one saved search. Working baseline counts were unchanged and Alembic reported no drift.

Local checks passed 137 backend tests, two frontend tests, Ruff, ESLint, TypeScript and both dependency audits. The disposable tailoring stack verified concurrent creation, rollback after a forced history insert failure, cross-user denial, CSRF, evidence selection, approval invalidation, source revocation, expiry and cascade deletion. No external application actions are enabled. See [Phase 5.2 planning](docs/PHASE_5_2_PLAN.md).
