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

## Phase 2.4

Bootstrap provisions roles and schemas. Alembic upgrades to the foundation revision before the restricted API starts. Both one-shot jobs should exit zero. Revision 0003_registration adds a restricted database operation for POST /api/v1/auth/register. Revision 0004_sessions adds restricted operations for POST /api/v1/auth/login, GET /api/v1/auth/me and POST /api/v1/auth/logout. Only active accounts can log in. New registrations remain pending. Account activation, email delivery and authentication pages are not provided. See the [session contract and isolated test guide](docs/SESSIONS.md).

Use the same-origin local API documentation at http://127.0.0.1:8000/docs. Send JSON with email, full_name and password (15–128 Unicode characters), and set X-Registration-CSRF to 1. Browsers supply Origin automatically. The API accepts exact HTTP localhost or 127.0.0.1 origins on ports 3000 and 8000. Cross-origin browser clients require an explicit future integration. Do not enable permissive CORS.

New and duplicate registrations both return HTTP 202 with the same message. Accounts start pending with the user role. An accepted request does not confirm ownership or availability of an email address. Invalid input returns 422, forbidden origin or missing custom header 403, non-JSON input 415 and bodies over 8192 bytes 413. Five requests per client IP are admitted per rolling 15 minutes after the origin/header check. HTTP 429 includes Retry-After. Redis failure, database failure or exhausted hashing capacity returns 503. See SECURITY.md for deployment boundaries.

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

* From the root run `.venv/Scripts/python -m uvicorn services.api.main:app --no-proxy-headers --no-access-log --reload`.
* From apps/web run `npm.cmd run dev`. API_ORIGIN defaults to http://127.0.0.1:8000.
* In the configured API shell set `$env:INTEGRATION='1'` and repeat pytest to include live SQL and Redis checks.

See [architecture](ARCHITECTURE.md), [roadmap](ROADMAP.md), [security](SECURITY.md) and [engineering instructions](AGENTS.md).

## Resume tailoring

Authenticated users can create a private tailored draft from an existing resume and match, retrieve versions, compare extracted claims, evaluate quality and explicitly approve or delete a draft. Approval leaves the source resume and profile unchanged. See [Phase 3 architecture](docs/PHASE_3_PLAN.md) for endpoints and limitations. Generation is deterministic and local. PDF/DOCX export and local model integration remain future options.

## Offline discovery
Phase 4.1 provides a synthetic source and normalized shared listings. Fixtures are fictional test data. No provider is contacted. See [the next discovery plan](docs/PHASE_4_2_PLAN.md).

## Internship search
Authenticated GET /api/v1/internships accepts title, location, mode, kind, skill, experience, page and size. Pages start at one and contain at most 50 results. Live sources are disabled. The API returns an empty list and live_sources_configured=false. See [source evaluation](docs/JOB_SOURCE_EVALUATION.md).

## Phase 4.3 offline discovery
GET /api/v1/internships also accepts company, preferred_skill, published_since and verified_hours. GET /api/v1/resumes/{resume_id}/internships uses the signed-in owner's completed draft and optional mode, location and kind preferences. Both endpoints exclude fixtures and return empty results while no source is approved.

## Private discovery
Under /api/v1/discovery, use GET and PUT or DELETE on /preferences, GET and POST on /searches, PUT or DELETE on /searches/{id}, and GET on /searches/{id}/run or /status. PUT replaces the resource. Changes require the session origin and CSRF header. Search intervals use hours from 1 to 168. Omit hours to disable scheduling. Stipends require a matching three-letter currency.

GET /api/v1/resumes/{resume_id}/internships accepts search_id and page. Candidate choices stay separate from resume evidence. Live results remain empty. Scheduled test counts refer exclusively to offline fixtures.

## Offline scheduler
Run scripts/init-env.py to initialize the missing local scheduler secret before building. The scheduler stays disabled in ordinary Compose startup. For an approved offline environment only, start with docker compose --profile offline-scheduler up --build -d discovery-scheduler and stop with docker compose --profile offline-scheduler stop discovery-scheduler. Startup enables retention cleanup. See [Phase 4 acceptance](docs/PHASE_4_ACCEPTANCE.md).

## Offline application drafts
Start with an approved tailored resume version. POST /api/v1/application-drafts with resume_id, version_id and opportunity. Use the literal practice-python for the fictional exercise or an eligible synthetic catalog UUID. GET the collection or an individual draft by ID. Use GET /{id}/history for the private event history.

Read the current material and sequence. POST /{id}/review with seq to mark the revision for review. POST /{id}/approve with the new seq to approve that material locally. POST /{id}/versions with seq and an ordered claim_ids array to revise the selection. POST /{id}/discard with seq to close a draft. All paths are relative to the collection. No operation submits anything.
