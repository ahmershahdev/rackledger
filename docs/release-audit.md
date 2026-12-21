# Release verification

Run the local test suite, including branch coverage, using Python 3.12 or
newer and the development dependencies.

```console
python -m pip install -e ".[dev,audit]"
python -m playwright install chromium firefox webkit
python -m coverage run --parallel-mode -m unittest discover
tox
node --test --experimental-test-coverage --test-coverage-branches=100 deployment/cloudflare/proxy.test.mjs tests/browser-scripts.test.mjs
```

The Docker audit requires a running Docker daemon. It creates a uniquely named
Compose project, a disposable PostgreSQL database, an application container,
and five independent user containers. Generated credentials and data belong
only to that stack.

```console
python tools/run_audit.py --rounds 30
python -m coverage combine
python -m coverage report -m --fail-under=100
```

Each operator creates and inspects deployments, submits and retries events,
checks terminal transitions, paginates history, verifies integrity, reads
metrics and timing, and attempts a write using a read-only token. Browser
contexts exercise sign-in, filtering, pagination, detail pages, navigation,
sign-out and tenant isolation at mobile, tablet and desktop widths. Firefox
and WebKit smoke checks exercise navigation, filtering and detail pages
at 320 px and 1440 px. The anonymous browser also checks metadata, footer links, cache contents, offline
navigation, reconnection, stored script injection, nonce enforcement and long
unbroken values on narrow screens. The Python suite also performs a real
certificate-verified HTTPS exchange against a local server.

The script records screenshots, request latency and a small PostgreSQL
benchmark in a unique subdirectory of the ignored `audit-results/` directory. It runs PostgreSQL
migration and API tests and removes the named stack and its volumes on exit.
The benchmark uses a separate schema and leaves the documented million-event
benchmark intact.

The public website uses HTTPS. The browser and API test stack uses loopback
HTTP within a local disposable environment. Deployment records are processed
by RackLedger to support querying, analytics and integrity verification.
Transport encryption protects data in transit. Operators must protect
database storage and backups.

## Verified results

Local audit, 2026-12-21.

| Check | Result |
|---|---|
| Python application, migrations, integration callback and benchmark | 1,352/1,352 statements and 340/340 branches covered |
| PostgreSQL suite | 59 tests passed |
| SQLite suite | 57 passed, two PostgreSQL/Compose-specific tests skipped |
| Cloudflare proxy and rendered browser scripts | Eight tests passed, 100% line, function and branch coverage |
| Docker stress | Five user containers, 500 deployments, 5,730 responses matched expected statuses |
| Stress latency | Per-user p95 146.55–164.21 ms, highest 541.90 ms |
| Final Docker audit | 150 workload deployments, 1,760 matched responses, 159 verified chains including demo and test runs |
| Browser compatibility | Chromium, Firefox and WebKit; widths from 320 px to 1440 px |
| Runtime and development dependency audit | No known vulnerabilities reported |
| Secret scanning | Gitleaks scanned 137 commits and the working tree, with no leaks found |
| Static security scan | No confirmed Bandit issues; Keystone's boolean role-validation option was a password-pattern false positive |

Latency is from the disposable local Docker stack and is sensitive to host
load. The stress workload uses a deliberately raised rate limit while separate
tests check enforcement of ordinary request, login and body limits.

Coverage includes RackLedger application code, WSGI, migrations, the Ansible
callback and the benchmark. Audit orchestration scripts are test harnesses.
The CI browser audit combines SQLite and PostgreSQL runs and enforces 100%
coverage.

## v1.0.1 release verification

The release image starts a standalone SQLite demo as a non-root user with a
read-only root filesystem and temporary writable storage. Release publication
checks the running dashboard and installed CLI version, verifies the image
archive checksum, and pushes that same image to GHCR before publishing the
GitHub release. Its OCI labels include version-specific Artifact Hub metadata.

All three Mermaid diagrams in the README were rendered with Mermaid 13, and the
themed status dropdown was exercised with Chromium, Firefox and WebKit.
