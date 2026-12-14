# Local database operations

Use the project root on P: and the dedicated hunter database only. Bootstrap changes database-wide PUBLIC access and uses cluster-wide role names. Do not run it on shared infrastructure. The initialized administrator is fixed to hunter_local in Compose and the peer map. Keep the original administrator and Redis passwords in the ignored .env. Run `python scripts/init-env.py` to append missing secrets. Existing values are preserved. Blank values must be corrected separately.

## Start and verify

Run `docker compose up -d --build --wait` on a new checkout. For backend-only changes with existing images, use `docker compose build api bootstrap migrate` followed by `docker compose up -d --no-build --wait`. Inspect `docker compose ps -a`. Bootstrap and migrate should exit zero. Existing PostgreSQL volumes are reused.

The bootstrap job provisions hunter_owner (no login), hunter_migrator (NOINHERIT with SET ROLE access to hunter_owner), and hunter_app (no role memberships). It rejects unmanaged name collisions and checks both login credentials. It does not rotate existing passwords. Only bootstrap receives all three database credentials. Treat Docker administration and access to .env as privileged. For production replace environment-based secrets with a secret manager.

Alembic connects as hunter_migrator, switches role inside the transaction, and maintains migrations.alembic_version. The owner controls app, audit and migrations. The first revision grants the runtime USAGE on app only. Future migrations must explicitly grant table operations and implement ownership policies. Use schema-qualified SQLAlchemy models derived from services/api/base.py and import future models in migrations/env.py. Review each generated migration and rehearse it against a separate restored database before upgrading. Never stamp an unknown database.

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
