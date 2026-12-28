# Local database operations

Use the project root on P: and the dedicated hunter database only. Bootstrap changes database-wide PUBLIC access and uses cluster-wide role names. Do not run it on shared infrastructure. The initialized administrator is fixed to hunter_local in Compose and the peer map. Keep the original administrator and Redis passwords in the ignored .env. Run `python scripts/init-env.py` to append missing secrets. Existing values are preserved. Blank values must be corrected separately.

## Start and verify

Run `docker compose up -d --build --wait` on a new checkout. For backend-only changes with existing images, use `docker compose build api bootstrap migrate` followed by `docker compose up -d --no-build --wait`. Inspect `docker compose ps -a`. Bootstrap and migrate should exit zero. Existing PostgreSQL volumes are reused.

The bootstrap job provisions hunter_owner (no login), hunter_migrator (NOINHERIT with SET ROLE access to hunter_owner), hunter_app and hunter_auth (no runtime role memberships). It rejects unmanaged name collisions and checks all login credentials. It does not rotate existing passwords. Only bootstrap receives all database credentials. Treat Docker administration and access to .env as privileged. For production replace environment-based secrets with a secret manager.

Alembic connects as hunter_migrator, switches role inside the transaction, and maintains migrations.alembic_version. The owner controls app, audit and migrations. The first revision grants the runtime USAGE on app only. Revision 0002_identity adds app.users, app.user_profiles, app.auth_sessions and audit.security_events. Future grants must remain explicit. Use schema-qualified SQLAlchemy models derived from services/api/base.py and import future models in migrations/env.py. Review each generated migration and rehearse it against a separate restored database before upgrading. Never stamp an unknown database.

- Check the revision with `docker compose run --rm --no-deps migrate alembic current`.
- Check metadata drift with `docker compose run --rm --no-deps migrate alembic check`.
- Retry reviewed migrations with `docker compose run --rm --no-deps migrate alembic upgrade head`.
- From PowerShell, run the transactional isolation probe with `Get-Content infrastructure/postgres/verify.sql -Raw | docker compose exec -T -u postgres postgres psql -X -v ON_ERROR_STOP=1 -U hunter_local -d hunter`. All probe objects roll back.

## Administrative recovery

TCP and ordinary socket logins require SCRAM. Only the postgres operating-system identity maps to hunter_local through the local socket. From a trusted Docker administrator shell run:

```powershell
docker compose exec -u postgres postgres psql -X -U hunter_local -d hunter
```

Verify current_user before maintenance. For a lost credential use the interactive psql backslash-password command with the affected role name, update only the corresponding secret in the protected environment file and recreate affected services. Never paste passwords into SQL, shell arguments or logs. The server reads the read-only HBA and peer mapping files mounted by Compose. If those files are damaged, recover the reviewed copies from a trusted backup before restarting. Do not enable blanket trust or remove the volume.

Before database changes, take a custom-format pg_dump and role export without password hashes outside the repository. Back up configuration separately, protect the files and verify checksums. Restore the dump with pg_restore --exit-on-error into an isolated PostgreSQL 17 cluster. Compare schema and row counts. A restore with --no-owner --no-acl tests data recovery only. Re-provision role passwords and verify permissions independently. Never test restoration over the live database.

## Identity schema and verification

Email uniqueness uses PostgreSQL lower(btrim(email)) on the generated email_normalized column. Input cannot contain whitespace. This is a case-insensitive product policy, not provider-specific alias or international address canonicalization. Profiles are optional one-to-one until registration creates them. User deletion cascades to profiles and sessions and nulls audit attribution. Only reason_code is allowed in event metadata.

The runtime receives selected user and session columns, profile reads and restricted profile updates, plus append-only event access. It cannot fetch password or token digests. Digest fields are deferred in ORM queries. No direct user or profile insertion or login privileges are granted. Security event inserts must omit server-generated columns and avoid implicit RETURNING, since the runtime cannot read the audit table.

The four tables force row security. Without a transaction-local hunter.user_id, user data is invisible and only unattributed audit inserts are allowed. Future trusted server code must derive the UUID from a validated session, use parameterized set_config with the local flag true inside the request transaction and never trust a client-supplied ID. The database role can set its own custom variables. These policies protect against accidental unscoped queries, not arbitrary SQL execution. Pre-authentication access is restricted to the functions below.

Run tests/identity.sql only on an isolated migrated empty database with psql -X -v ON_ERROR_STOP=1 as the test administrator. It switches to the actual restricted role for permission tests and rolls fixtures back. CI runs this after the Phase 2.1 probe. Rehearse downgrade to 0001_foundation only on disposable clusters because that downgrade removes identity tables.

For restoring the pre-2.2 role export, initialize the recovery cluster with hunter_local as the original bootstrap administrator. Skip only its duplicate CREATE ROLE statement in the restore stream. Apply the remaining role definitions and memberships before pg_restore --create. The export intentionally excludes password hashes.

## 0003_registration

The API can execute app.register_candidate(text,text,text,uuid). PUBLIC cannot. The function runs as the non-login, non-BYPASSRLS owner with forced RLS, a fixed search path and narrow INSERT policies. It generates the candidate UUID internally, sets a transaction-local actor and restores the previous context before returning. Role, account state and verification fields are not inputs. The database unique constraint arbitrates concurrent registrations. The operation returns no user information.

The API validates inputs, bounds hashing and handles origin and rate checks before invoking the function. Database credentials are privileged relative to public API callers. Keep them private. A downgrade removes only the registration function and its three policies. Rehearse it on an isolated database only.

## 0004_sessions

No new tables. Scoped owner policies and three fixed-search-path functions allow authentication without granting the API role direct access to password hashes or session digests. The owner remains subject to forced RLS. Functions are executable by hunter_app and not PUBLIC. See [session operations](../docs/SESSIONS.md). Downgrade removes the new functions and policies but preserves session records. Plan explicit session revocation before any production rollback to avoid reviving previously issued cookies on re-upgrade.

## 0005_auth_hardening

Run scripts/init-env.py to populate the independent AUTH_DB_PASSWORD. Before upgrading an existing stack, verify a backup by restore. Coordinate bootstrap, migration and API replacement because the old proof functions are removed. The trigger also runs for already restricted accounts during upgrade. This revision is forward-only. For recovery restore the verified backup into a separate cluster and invalidate restored sessions before serving traffic.


## 0006_email_verification

Run scripts/init-env.py to generate independent MAILER_DB_PASSWORD and VERIFICATION_OUTBOX_PASSWORD values when missing. Bootstrap provisions hunter_mailer without elevated privileges. The migration adds forced-RLS verification and outbox tables, narrowly scoped functions and a restriction trigger. Existing account states and sessions are unchanged.

This is a forward-only migration. Back up and rehearse restoration before applying it. A rollback requires stopping incompatible services and restoring a verified backup into a separate database while preserving the migrated database. Do not drop existing volumes or recovery databases. Rotate the outbox key only with a plan to drain or re-encrypt outstanding envelopes.

## Phase 2.6 profile management

No migration was required. Revision 0006_email_verification retains the existing forced RLS policy on app.user_profiles and hunter_app column-level UPDATE grants for permitted profile fields and updated_at. Ownership is not writable. The isolated profile integration suite verifies runtime grants and cross-user isolation.

## 0007_resume_intake

Adds app.resumes and app.resume_versions with composite ownership references, unique per-user content hashes, private object keys, size and status constraints, and scan indexes. Both tables enforce forced RLS. The API can read only permitted metadata and execute the quota-checked creation function. The separate hunter_scan role can claim and finish leased jobs and check whether an object is referenced. It cannot read account tables or directly update intake rows.

Before upgrading, initialize the new SCAN_DB_PASSWORD with scripts/init-env.py, back up the database and verify restoration in isolation. Rehearse a populated upgrade and compare baseline counts. The migration is forward-only. Recover from a verified backup using the documented isolated recovery procedure. Do not delete the existing volume or recovery databases.

## 0008_resume_parsing

Adds versioned parse jobs and private text blocks with composite ownership foreign keys, forced RLS, uniqueness and bounded content. The API can read owner-scoped status columns only. The separate hunter_parse role executes claim and finish functions without direct text or account access. Jobs use 120-second leases and at most three attempts. The worker expires completed and partial blocks after 30 days.

Initialize PARSE_DB_PASSWORD with scripts/init-env.py before bootstrap. Back up and verify restoration in isolation, then rehearse a populated upgrade and compare counts. This migration is forward-only. Preserve existing volumes and recovery databases. Verify Alembic consistency after upgrade.

## 0009_resume_extraction

Adds versioned extraction jobs, candidate drafts, claims and evidence with forced RLS and composite ownership references. The hunter_extract role can only execute the claim and finish functions. The finish function validates source spans and publishes all results in one transaction. A text-block deletion trigger removes derived drafts and invalidates leases.

Run scripts/init-env.py to generate the independent EXTRACT_DB_PASSWORD before bootstrap. Back up and verify restoration in an isolated database, rehearse a populated upgrade, compare counts and run alembic check. This revision is forward-only. For recovery, preserve the working database and restore a verified backup to a separate database before coordinated service rollback. Never remove existing volumes or recovery databases.

Enable extraction with docker compose --profile resume-extract up -d --build resume-extract-worker. Clean scanning and parsing must also be enabled for new uploads to progress. The worker consumes completed parses from PostgreSQL and does not access document storage.

## 0010_resume_matches

Adds private match results with a composite foreign key to the candidate draft, versioned input uniqueness, a bounded JSON result and forced RLS. The runtime may select and insert its own matches but cannot update or delete them. Raw job descriptions are not persisted. Draft deletion cascades to associated matches.

This revision is forward-only. Verify a logical backup by restoring it in isolation, rehearse with populated data, compare counts and run alembic check before upgrading. Preserve existing volumes and recovery databases. Restore to a separate database for recovery.

## 0011_resume_drafts

Adds owner-scoped tailored resumes, immutable versions and approvals. Composite references bind drafts to the matching source. A fixed-search-path trigger validates selected evidence. The runtime cannot update versions or directly delete drafts. Scoped functions delete or prune owned drafts. Expiry is 30 days and source deletion cascades.

The forward-only migration was verified by restoring a logical backup into an isolated database, rehearsing a populated upgrade and running Alembic consistency checks. Preserve volumes and recovery databases. Schedule independent production cleanup of expired records.

## 0012_job_discovery_foundation
Adds app.job_sources and app.job_listings. The migration seeds only the offline policy. Public catalog data has no user ownership. Runtime access is read-only and fixture writes run as owner in isolated transactions. Source and external ID form a unique pair. Verification timestamps guard against stale updates. Back up and restore before upgrading. Downgrade drops both catalog tables and requires separate data preservation if populated.

## 0013_catalog_rls
Apply through head. Both shared tables enforce forced RLS with a shared read policy for hunter_app and a management policy for hunter_owner. No account identity is required for shared rows.

## 0014_job_ingestion
Run role bootstrap before this forward-only revision. It adds forced-RLS job_attempts, source/time and catalog ordering indexes and restricted fixture ingestion grants. Existing source policy stores approval and quota. Listing verified timestamps track successful observations. Rehearse restoration and populated upgrades before migration. Recovery requires a verified backup.

## 0015_personalized_discovery
Bootstrap the NOLOGIN hunter_schedule role before migrating. The discovery_settings table separates preferences and saved searches. Composite foreign keys protect run ownership and cascade deletion. Scheduled time and search ID identify a run. Replacement clears history and invalidates outstanding leases. Settings expire 180 days after writing. History is visible for 30 days. Claim ticks prune expired rows, so physical deletion requires regular ticks. The API also prunes expired settings on mutation. Rehearse against a restored backup and populated fixtures. This revision is forward-only.

## 0016_discovery_operations
Initialize the scheduler password and run bootstrap before migration. Existing forced RLS and ownership keys remain. Claim skips expired settings and completion checks account status again. Maintenance removes at most ten expired settings plus associated child rows, 100 terminal history records older than 30 days, 100 old observations without pending delays and 100 eligible synthetic expired listings per pass. Listings require over 30 days since verification and a recent successful authorized source observation. Unknown or merely stale listings are preserved. These fixture thresholds do not establish provider retention rights. Cleanup runs only when the offline worker runs. Restore from a verified backup for rollback.

## 0017_application_drafts
Forward-only migration introducing app.application_drafts and app.application_history. Composite foreign keys tie each version and event to the same owner. Forced RLS hides expired and unapproved sources. Runtime grants permit reads and column-scoped inserts. No history updates or deletes are granted. Drafts inherit the tailored source expiry of at most 30 days. Deleting the source cascades through history. Physical cleanup follows the existing lazy tailoring prune, so expired rows can remain inaccessible until pruning runs. Restore a verified backup for rollback.
