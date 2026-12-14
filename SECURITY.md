# Security

This foundation is intended for local development only. Keep it off public networks. Registration has rate limits and scoped database writes. Login and authenticated session handling are not implemented. Do not upload personal information or production credentials.

* Keep .env out of source control and shared folders. Use generated development credentials and a secret manager for later deployment. Avoid sharing full Compose configuration output.
* Only the web and API ports bind to host loopback. Keep API_ORIGIN under operator control. The status page never displays exception messages.
* The API uses hunter_app. Only bootstrap receives both privileged and runtime database credentials. Protect Docker access. See [database operations](database/MIGRATIONS.md) for role boundaries and peer recovery.
* Do not rely on local volumes for backups. Test restoration before storing valuable data.
* Report issues privately to the maintainer using a private security advisory when available. Include affected versions and sanitized reproduction steps. Exclude credentials, resumes and raw logs.

Before enabling external actions, require explicit permissions, approved sources, duplicate prevention and audit trails. Treat documents and job descriptions as untrusted input. Never bypass platform protections.

## Phase 2.3 registration

* Keep the API on loopback. The CSRF defense combines an exact origin allowlist, a required non-simple request header, JSON and rejection of cross-site fetches. The header is a public marker, not a credential. No CORS preflight permission is granted. Revisit the allowlist and use TLS before deployment.
* Uvicorn ignores forwarded IPs. The Redis sliding window uses the socket peer IP and Redis server time. NAT or Docker may group clients under one address. Configure trusted proxies explicitly before introducing a reverse proxy. Redis keys expire after 15 minutes. An uncertain timeout can consume an attempt but cannot create a user.
* Email uses a validated ASCII local part, IDNA domain, whitespace trimming and case normalization. No delivery or ownership check is performed. Passwords are never trimmed. Argon2id uses 64 MiB, three iterations and one lane. Two simultaneous hashes per process are allowed. Size workers accordingly.
* Audit records contain a generated request identifier, event, outcome, optional new user ID and fixed reason codes. Never log bodies, database parameters or credentials. Rejected requests use a separate audit transaction with a sanitized logging fallback. Success auditing is part of the registration transaction.
* Run tests/registration_stack.py only on an isolated Compose project using a temporary database named hunter_registration_test with its own Redis. It creates synthetic records and injects a temporary failing constraint. Never run it on the development volume. See the foundation workflow for the invocation.
