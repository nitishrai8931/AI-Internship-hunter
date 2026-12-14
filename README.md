# AI Internship Hunter

AI Internship Hunter is a local foundation for a job and internship assistant. Phase 1 delivers a responsive service status page, a health API, pooled database connections, container orchestration and automated tests. Accounts, resume processing and application submission are planned for later phases.

## Phase 1 verification

Docker Desktop on WSL 2 built the application images and started all four services. All passed their health checks with zero restarts during verification.

| Service and stack | Integration result |
| --- | --- |
| Next.js 16, TypeScript, Tailwind CSS | The page, CSS and JavaScript returned HTTP 200. The page displayed “All systems operational” and the web container reached the API. |
| Python 3.13, FastAPI, Uvicorn | Both health routes and Swagger UI returned HTTP 200. Readiness checked both data stores. |
| PostgreSQL 17, SQLAlchemy, psycopg | A live `SELECT 1` returned 1. A named Docker volume holds the data. |
| Redis 7, redis-py | Authenticated `PING` returned `PONG`. Redis rejected unauthenticated access. |

## Start locally

Use Docker Desktop in Linux container mode with WSL 2 and Docker Compose. Run the following in PowerShell. Use Python 3.13 to append missing environment keys without replacing existing values.

```powershell
Set-Location P:\ai-internship-hunter
python scripts/init-env.py
docker compose up --build -d --wait
docker compose ps
Invoke-RestMethod http://127.0.0.1:8000/live
Invoke-RestMethod http://127.0.0.1:8000/health
```

Open [system status](http://127.0.0.1:3000) and select **Check again**. The [API documentation](http://127.0.0.1:8000/docs) describes the endpoints. Expect `ok` for both PostgreSQL and Redis. An unavailable dependency causes `/health` to return HTTP 503 while `/live` can still succeed.

Use `docker compose logs --tail 50` to investigate problems, `docker compose stop` to pause the stack and `docker compose start` to resume it. Keep the original local environment settings with the initialized PostgreSQL volume. Changing the environment file alone does not rotate database credentials.

## Local security and production requirements

Only the web and API ports bind to host loopback. The data stores stay on the Compose network. The Phase 1 audit found no exposed secrets in Git-eligible files. Git ignores `.env` and includes a blank password template in `.env.example`. Review staged changes before each commit.

PostgreSQL reported two initialization warnings.

* **No usable system locales were found.** The database used UTF8 with `en_US.utf8` collation and character classification. Queries passed, but language-specific sorting was not tested. Before production, provision the required locales and verify sorting and case conversion with representative names.
* **Trust authentication for local connections.** Phase 2.1 replaced local trust with restricted peer recovery and SCRAM. See [database operations](database/MIGRATIONS.md).

## Phase 2.2

Bootstrap provisions roles and schemas. Alembic upgrades to the foundation revision before the restricted API starts. Both one-shot jobs should exit zero. Revision 0002_identity adds four empty identity tables and access policies. Registration, authentication and profile endpoints remain unimplemented.

## Development checks

Use Python 3.13, Node 24 or 26 and npm. These commands do not require running databases.

```powershell
python -m venv .venv
.venv/Scripts/python -m pip install -r services/api/dev.txt
.venv/Scripts/python -m pytest -q
.venv/Scripts/ruff check services tests scripts
Set-Location apps/web
npm.cmd ci
npm.cmd run lint
npm.cmd test
npm.cmd run build
```

For native execution use separate terminals. Supply POSTGRES_DB, POSTGRES_USER set to hunter_app, POSTGRES_PASSWORD sourced only from APP_DB_PASSWORD, and REDIS_PASSWORD. Never load the whole Compose .env into the API. The native API defaults to localhost ports 5432 and 6379. Override POSTGRES_HOST, POSTGRES_PORT, REDIS_HOST and REDIS_PORT as needed. Compose keeps these ports private.

* From the root run `.venv/Scripts/python -m uvicorn services.api.main:app --reload`.
* From apps/web run `npm.cmd run dev`. API_ORIGIN defaults to http://127.0.0.1:8000.
* In the configured API shell set `$env:INTEGRATION='1'` and repeat pytest to include live SQL and Redis checks.

See [architecture](ARCHITECTURE.md), [roadmap](ROADMAP.md), [security](SECURITY.md) and [engineering instructions](AGENTS.md).
