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
