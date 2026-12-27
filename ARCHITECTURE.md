# Architecture

## Phase 1 request path

The browser requests a dynamically rendered Next.js App Router page. The server fetches FastAPI /health without caching or following redirects. A nine-second deadline prevents hanging page loads. Only the server reads API_ORIGIN. The browser receives status labels and the UTC check time.

FastAPI runs synchronous dependency checks in its thread pool. SQLAlchemy caches a process-local engine with stale connection checks. A pooled psycopg connection executes SELECT 1. The Redis client uses its own pool and PING. Probe failures are isolated so a working dependency remains visible.

| Route | Contract |
| --- | --- |
| GET /live | HTTP 200 if the API can handle requests, independent of stores |
| GET /health | HTTP 200 when both probes pass, otherwise 503 with per-service status |

Compose starts the API after the data stores pass their checks. The web service can render an outage when the API becomes unavailable. A named volume holds PostgreSQL data. Redis is disposable. A volume alone provides no disaster recovery.

## Boundaries for later phases

Keep business logic in the Python modular monolith. Bootstrap provisions roles and schemas. Alembic uses hunter_migrator with transaction-scoped hunter_owner access. The API starts as hunter_app after migration success. Reserve agents/ for domain workflows and workers/ for independent Celery processes. Future external actions require durable idempotency records, permission checks and an approval default. Do not automatically retry uncertain submissions. No queues, AI providers or storage buckets are required today.

## Phase 2.4 authentication boundary

FastAPI owns authentication. Redis holds rolling attempt counters only. PostgreSQL validates, expires and revokes sessions. The current_user dependency opens a transaction for protected handlers and establishes user context through a server-side token lookup. No browser-supplied user ID is trusted. See [session lifecycle](docs/SESSIONS.md).
