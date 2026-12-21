# RackLedger

A deployment history service for servers. It records who deployed what to which machine, every step that ran, how long
it took and why it failed, and answers questions about it through a versioned API and a command line.

## The problem

When a server fails to deploy, the evidence is spread over logs that rotate away. OpenStack Ironic keeps a node history
of errors, pruned by age and count. Teams also need the successful runs, the timing of each step and the person or job
that started them, kept as long as they choose and across more than one deployment tool.

## What makes it different

- Records complete runs with their steps, not only errors, so a slow or flaky step shows up as a trend
- History is append-only and hash-chained: an edited or deleted record is detectable
- Failures are grouped by a normalised fingerprint, so 40 failures read as 3 causes
- Accepts events from any tool through one small schema, with an importer for Ironic node history
- API microversions and an OpenStackClient plugin, the way OpenStack projects ship them

## Getting started

RackLedger includes a Flask dashboard, deployment API, Python client, and cliff command line. To explore the seeded sample workspace using Python 3.12 or newer:

    python -m pip install -e ".[dev]"
    rackledger-serve

Open http://localhost:8000. By default the local service uses SQLite and loads sample deployments. The public dashboard only exposes the reserved demo project. The authenticated API supports PostgreSQL for production.

![RackLedger deployment overview](docs/media/overview.png)

[Deployment detail](docs/media/deployment.png) · [Mobile view](docs/media/mobile.png) · [Walkthrough](docs/media/walkthrough.webm)

## Configuration

Set configuration options using oslo.config or the corresponding RACKLEDGER_ environment variables.

| Environment variable | Purpose |
|---|---|
| RACKLEDGER_DATABASE_URL | SQLAlchemy database URL (PostgreSQL uses postgresql+psycopg) |
| RACKLEDGER_SECRET_KEY | Random session signing secret, at least 32 characters |
| RACKLEDGER_TOKENS | JSON object mapping SHA-256 token digests to project, actor and roles |
| RACKLEDGER_DEMO | Enable the isolated sample workspace |
| RACKLEDGER_SECURE_COOKIES | Keep true behind HTTPS, set false for local HTTP only |
| RACKLEDGER_RATE_LIMIT | Requests per IP per minute |
| RACKLEDGER_PUBLIC_URL | Canonical public HTTPS origin |
| RACKLEDGER_HOST | HTTP listening address (defaults to loopback, Docker uses all container interfaces) |
| RACKLEDGER_PORT | HTTP listening port |
| RACKLEDGER_TRUSTED_PROXY | Explicit trusted reverse-proxy IP, if deployed behind one |
| RACKLEDGER_TRUSTED_PROXY_COUNT | Number of trusted proxy hops (default 1) |

Generate a token with rackledger-manage token. Put the digest in the server-side mapping, such as the following illustrative shape.

    {"<sha256 digest>":{"project":"my-project","actor":"operator","roles":["member"]}}

Keep the original token private and set RACKLEDGER_TOKEN and RACKLEDGER_ENDPOINT in the client environment. Roles are reader, member and admin. Every API request is scoped to the token's project.

For production, use HTTPS, PostgreSQL, a persistent secret and explicit token configuration. Run alembic upgrade head before launching the service. Docker Compose includes PostgreSQL and runs migrations at startup. Set RACKLEDGER_DB_PASSWORD and RACKLEDGER_SECRET_KEY before running docker compose up --build. Use a URL-safe database password.

## API and CLI

Send X-Auth-Token and optionally OpenStack-API-Version: rackledger 1.1. Version 1.0 is the default.

| Method | Path | Purpose |
|---|---|---|
| GET / POST | /v1/servers | List or register a server |
| GET / POST | /v1/deployments | List or create a deployment |
| GET | /v1/servers/{id}/history | Filter and paginate server history |
| GET | /v1/deployments/{id} | Deployment metadata |
| GET / POST | /v1/deployments/{id}/events | List or ingest events |
| GET | /v1/deployments/{id}/steps | Step details |
| GET | /v1/deployments/{id}/verify | Verify the event chain |
| GET | /v1/failures | Grouped failure messages |
| GET | /v1/timing?step=Write%20image | Step duration statistics |
| GET | /v1/metrics | Project-scoped Prometheus metrics |
| GET | /v1/servers/{id}/ironic-history | Imported node history |

Register a server with {"name":"node-01"} and create a deployment with {"server_id":"<id>","image":"ubuntu-24.04","source":"shell"}. The server assigns the initial queued state. Send a state event with {"id":"start-1","kind":"state","payload":{"state":"running"}}. Record a step using {"id":"step-1","kind":"step","payload":{"order":0,"name":"Write image","state":"succeeded","duration":1200}} and finish with a state event. Failed terminal states require an error message. Event IDs must be stable and unique within the project.

    rackledger server list -f json
    rackledger server create node-01 -f json
    rackledger deployment create SERVER_ID --image ubuntu-24.04 --source shell
    rackledger history list SERVER_ID -f table
    rackledger history show DEPLOYMENT_ID -f yaml
    rackledger history verify DEPLOYMENT_ID
    rackledger-manage verify

Lists return a next_marker when more results are available. Pass it back using --marker or the HTTP marker parameter. The OpenStackClient extension exposes the same commands prefixed with rackledger.

## Operations

Use rackledger-manage archive --days 90 to move completed event chains into the archive in bounded transactions. The API and verify command still read archived event chains. Keep database backups.

Import Ironic node history with rackledger-manage import-ironic --endpoint HTTPS_URL --node NODE_ID --project PROJECT --server SERVER_ID and the IRONIC_TOKEN environment variable. Imported records preserve their original identity, severity, message and timestamp.

Failure notifications use an outbox. Configure RACKLEDGER_WEBHOOK_URL and RACKLEDGER_WEBHOOK_SECRET and schedule rackledger-manage deliver-webhooks --project PROJECT. Deliveries are signed with HMAC-SHA256 and have stable delivery identifiers for deduplication.

To record Ansible tasks, set ANSIBLE_CALLBACK_PLUGINS to integrations/ansible and ANSIBLE_CALLBACKS_ENABLED to rackledger. Set RACKLEDGER_ANSIBLE_DEPLOYMENTS to a JSON host-to-deployment mapping and RACKLEDGER_ANSIBLE_RUN_ID to a producer run identifier. Start deployments before running the playbook.

## Verification

    tox

The unit and functional suites use local fixtures. Set RACKLEDGER_API_TEST_DATABASE_URL and RACKLEDGER_TEST_DATABASE_URL to a dedicated PostgreSQL test database for PostgreSQL API and migration verification.

See the [security review](docs/security.md) and the [million-event PostgreSQL benchmark](docs/performance.md).

Run the [five-operator Docker and Playwright audit](docs/release-audit.md) for browser, concurrency and release verification.
See [contributing](CONTRIBUTING.md), [code of conduct](CODE_OF_CONDUCT.md) and [security policy](SECURITY.md).

## Status

The complete roadmap is verified, including the million-event PostgreSQL benchmark. [Release v1.0.0](https://github.com/ahmershahdev/rackledger/releases/tag/v1.0.0) includes a checksummed Linux AMD64 Docker image archive. Download the archive and its checksum, verify it, then import the image with `docker load -i rackledger-v1.0.0-linux-amd64.tar.gz`.

| Milestone | Target | Result |
|---|---|---|
| M1 MVP: servers, deployments and history | 2027-02-28 | Record a deployment with its steps and read it back through the API and one command. |
| M2 Microversions, policy and authentication | 2027-03-28 | The API behaves like an OpenStack service. |
| M3 OpenStackClient plugin and importers | 2027-04-25 | Use it from the tools operators already have. |
| M4 Analysis and integrity | 2027-05-23 | Answers, not only records. |
| M5 Documentation and v1.0.0 | 2027-06-20 | Ready for someone else to run. |

## Stack

Python, Flask, SQLAlchemy, Alembic, PostgreSQL, oslo.config, oslo.policy, osc-lib and cliff, tox, stestr, Sphinx,
GitHub Actions, Docker Compose.

## Out of scope

Deploying servers, monitoring live hardware, rack diagrams, billing.

## License

Apache-2.0.


## Hosted demo

Explore the [live sample workspace](https://rackledger.ahmershah.dev/).

The Git-connected Vercel project exposes the WSGI entry point at wsgi.py.
The public sample workspace uses disposable serverless storage when a
persistent database is not configured. Authenticated workspaces require
PostgreSQL, a server-side signing secret and a token mapping.

Cloudflare routes the canonical hostname to the GitHub-connected production
origin. Deploy the proxy from deployment/cloudflare with an authenticated
Wrangler session and the production origin as UPSTREAM_ORIGIN. The proxy
preserves the configured origin variable on deployment and carries response security and caching headers.
