# Security review

## Authentication and scope

API requests require a project-scoped token. The service stores SHA-256 digests
of generated high-entropy tokens and checks roles with oslo.policy. Reader
tokens cannot mutate records. Admin and member tokens can ingest records
within their own project. Every object lookup uses the authenticated project.
The optional Keystone middleware verifies its own tokens and identity headers.

Dashboard access uses a signed, HTTP-only, SameSite=Strict session cookie.
An eight-hour session lifetime and token-map revalidation limit access after
revocation. HTTPS and a persistent random signing key are required for a
production deployment. The sample project is reserved and cannot be assigned
to a configured token.

## Request handling

Browser mutations require a session-bound CSRF token. API mutations require
explicit header authentication and JSON. Requests are limited to 64 KiB,
bounded pagination and validated event fields. The rate limiter uses atomic
database increments with expiring per-IP time buckets, shared by workers.

Every HTML response has a fresh content security policy nonce, with a strict
script policy, same-origin styles, clickjacking protection and restricted
browser permissions. Jinja escapes untrusted data. SQLAlchemy binds query
values instead of interpolating SQL. Static assets are fingerprinted by
content and deployment data is served with no-store.

Public static text assets negotiate Brotli or gzip and use representation-specific
ETags. Dynamic responses use `no-store, no-transform` to prevent shared caching
and instruct intermediaries to avoid transforming them. The Cloudflare proxy
also requests identity encoding from the origin for authenticated, sign-in,
and other private routes to avoid compressing session-bound secrets.
It also applies `no-store` at the edge to stale or unversioned static URLs,
while preserving immutable caching for current content fingerprints.
The offline worker caches only a generic offline page and a versioned
stylesheet. It never caches authenticated workspace responses or API data.

The HTTP server defaults to loopback for local use. Compose binds the app
inside its container and publishes the port on loopback. The app runs as a
non-root user with a read-only root filesystem, dropped capabilities and no
new privileges. Waitress limits request bodies, headers and inactive channels.

References: [OWASP CSRF prevention](https://cheatsheetseries.owasp.org/cheatsheets/Cross-Site_Request_Forgery_Prevention_Cheat_Sheet.html),
[content security policy](https://cheatsheetseries.owasp.org/cheatsheets/Content_Security_Policy_Cheat_Sheet.html),
[SQL injection prevention](https://cheatsheetseries.owasp.org/cheatsheets/SQL_Injection_Prevention_Cheat_Sheet.html).

## Integrity and concurrency

PostgreSQL locks the deployment row during an event transaction, and SQLite
serializes writes with BEGIN IMMEDIATE. The event identity and deployment
sequence have unique constraints. State transitions, step records, failure
group updates, webhook outbox entries and hash head updates commit together.
The retention command copies and verifies a completed chain before deleting
its hot rows in the same transaction. Backups and restricted database
administration remain important because hash chains alone cannot prove
the integrity of a database whose complete history and head have been rewritten.

## Verification

- Unit and functional tests ran against SQLite and PostgreSQL 17.
- Concurrent duplicate ingestion, cross-project access, role restrictions,
  invalid transitions, input validation, CSRF and event tampering are covered.
- The real command line and OpenStackClient extension ran against Compose.
- pip-audit reported no known vulnerabilities in the audited environment after
  upgrading pip to 26.3.1. Runtime dependencies are pinned with hashes.

Production TLS, reverse-proxy configuration, database backups, secret rotation
and live Keystone configuration belong to the operator's deployment environment.
