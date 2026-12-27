# Phase 2.4 session contract

The API is browser-first and same-origin. Registration creates a pending user and does not issue a session. Only active accounts can sign in. Phase 2.5 adds email verification and a local-only delivery outbox. Use the isolated tests below for a successful login without touching development accounts.

## Requests

1. POST `/api/v1/auth/login` from an allowed origin with JSON fields `email` and `password` and the custom header `X-Auth-CSRF: 1`. The header prevents a simple browser form submission. It is not a secret. Never allow untrusted credentialed CORS. Missing or foreign origins and cross-site fetches fail with 403.
2. On HTTP 200 the browser stores a new host-only HttpOnly SameSite=Lax cookie. The response includes a session-bound `X-CSRF-Token` header. Keep this CSRF value in memory. Never log it. Responses use Cache-Control no-store.
3. GET `/api/v1/auth/me` with the cookie for the current ID, email and role. Its response header recovers the current CSRF token after reload. No password hash, raw session identifier or database session ID is returned in JSON.
4. POST `/api/v1/auth/logout` with the cookie and copy the CSRF value to `X-Auth-CSRF`. Success revokes the session in PostgreSQL and expires the cookie. On a storage failure the API returns 503 without claiming logout succeeded. Retry after recovery.

Credentials use registration normalization and password bounds. Invalid credentials, pending, suspended and disabled accounts return the same 401. Invalid or expired sessions return 401. Missing or incorrect CSRF protection is rejected. Login allows ten attempts per socket IP and five per normalized email per rolling fifteen minutes, including successful attempts. Redis holds hashed keys. A rejected request returns 429 and Retry-After. The hash workers are shared with registration. Saturation or unavailable infrastructure returns 503. Redis failure blocks new login while PostgreSQL-backed sessions remain usable.

## Deployment and lifecycle

Compose defaults to local HTTP on loopback. In production set APP_ENV=production and AUTH_ORIGIN to the exact HTTPS origin without a path. TLS termination is required. The cookie then uses Secure and the __Host- prefix, Path=/ and no Domain attribute. The local cookie uses a different name. Do not deploy the local mode publicly. Uvicorn ignores forwarding headers. Revisit trusted proxy configuration before exposing the API through a proxy.

SESSION_IDLE_SECONDS defaults to 43200 and SESSION_LIFETIME_SECONDS to 604800. Positive seconds only, idle no greater than lifetime and a 30-day absolute maximum. The absolute deadline is fixed at issue. Validation renews the idle deadline only up to that cap. Login always generates a fresh random 256-bit token and revokes the presented session in the same transaction. Each request checks the account state and password change timestamp. Expiry, rotation, restriction and logout create revocation events. Expired records are retained pending a retention policy. No Redis session cache is used.

## Database boundary

Revision 0005_auth_hardening replaces the custom proof. Only the dedicated hunter_auth login pool can call the exact-address credential lookup and session issuer as a runtime role. Neither runtime role can select password hashes or token digests directly. The API verifies Argon2id with argon2-cffi and upgrades older four-lane hashes on successful login. Both supported profiles use 64 MiB, three iterations, a 16-byte salt and 32-byte output. Unknown accounts receive dummy verification. The issuer checks the active account and original row version under lock. A concurrent account update can require a login retry.

Suspension and disabling revoke all outstanding sessions within the status transaction. Reactivation never restores them. A separate policy lookup target supports validation under forced RLS. Only successful validation sets hunter.user_id. Keep the database private and use TLS outside local development.

Only SHA-256 token digests reach PostgreSQL. The validation function locks one session, establishes the database-verified user ID transaction-locally and enforces expiry. The current_user dependency keeps this transaction open for the protected handler. SQL parameters are hidden and audit events contain only request IDs, fixed reason codes, outcomes and permitted user references. Database outages use redacted application logs.

## Rehearse without touching the working database

Use a fresh project name and Compose supporting !override and !reset. The test overlay replaces database storage with tmpfs and removes host API ports. Do not run the fixture script against development data. Use separate fresh stacks for registration and session tests to avoid shared throttle counters.

```powershell
$stack = @('-p','hunter-session-check','-f','compose.yaml','-f','tests/compose.sessions.yaml')
docker compose @stack up --build -d --wait api
docker compose @stack run --rm --no-deps -v "${PWD}/tests:/checks:ro" bootstrap python /checks/session_stack.py
docker compose @stack down
```

This project is disposable. Stopping its database discards its test fixtures. The default Compose project and named volume are separate. The session fixture runner uses administrative credentials only to prepare synthetic account states and inspect outcomes. HTTP calls use the restricted API.


## Email verification

POST /api/v1/auth/verification/resend accepts JSON with email. It returns the same 202 response for unknown, active and restricted accounts. POST /api/v1/auth/verification/confirm accepts a token in JSON and returns 200 once or a generic 400 for invalid, expired or revoked tokens. Both require an allowed Origin and X-Auth-CSRF: 1. Redis limits requests by socket IP and limits resend attempts by normalized address. Storage or limiter failure returns 503.

Registration creates a pending account and queues encrypted delivery in the same transaction. Tokens are random, expire after one hour and are stored as SHA-256 digests in verification records. Resending invalidates previous tokens. Only pending accounts can be activated. Suspension and disabling revoke outstanding tokens. Existing active accounts keep their status and can continue to sign in.

Use a fresh disposable stack for tests/verification_stack.py. The optional mail profile runs only the local encrypted capture transport. It does not send email. Run docker compose --profile mail run --rm mailer to process up to 100 queued messages into the ignored .venv/local-mail directory. Keep that directory private. Capture files contain encrypted envelopes. Use the isolated integration test for end-to-end confirmation without writing tokens to logs. A future real provider must implement idempotency using the outbox message ID.

## Profile management

GET /api/v1/profile returns the current active user's profile. PATCH /api/v1/profile accepts a JSON object containing only permitted profile fields. Supply the session cookie, the allowed Origin and X-Auth-CSRF using the X-CSRF-Token returned by login or GET /api/v1/auth/me. Omitted fields remain unchanged. Null clears optional fields. Full name cannot be null. Unknown fields, invalid values and oversized bodies are rejected without echoing input. An expired or revoked session returns 401 and a failed CSRF check returns 403.

Permitted fields are full_name, headline, bio, location, country_code, timezone, experience_level, preferred_work_mode, linkedin_url, github_url and portfolio_url. URLs must use HTTPS. Concurrent partial updates preserve disjoint fields. Concurrent writes to the same field use the last committed write. Profile responses are not cached.
