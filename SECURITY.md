# Security

This foundation is intended for local development only. Keep it off public networks. No authentication, rate limiting or tenant controls exist yet. Do not upload personal information or production credentials.

* Keep .env out of source control and shared folders. Use generated development credentials and a secret manager for later deployment. Avoid sharing full Compose configuration output.
* Only the web and API ports bind to host loopback. Keep API_ORIGIN under operator control. The status page never displays exception messages.
* The API uses hunter_app. Only bootstrap receives both privileged and runtime database credentials. Protect Docker access. See [database operations](database/MIGRATIONS.md) for role boundaries and peer recovery.
* Do not rely on local volumes for backups. Test restoration before storing valuable data.
* Report issues privately to the maintainer using a private security advisory when available. Include affected versions and sanitized reproduction steps. Exclude credentials, resumes and raw logs.

Before enabling external actions, require explicit permissions, approved sources, duplicate prevention and audit trails. Treat documents and job descriptions as untrusted input. Never bypass platform protections.
