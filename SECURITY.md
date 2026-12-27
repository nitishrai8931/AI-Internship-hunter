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
