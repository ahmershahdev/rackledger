<div align="center">
  <img src="rackledger/static/mark.svg" width="88" height="88" alt="RackLedger logo">
  <h1>RackLedger</h1>
  <p><strong>Auditable server deployment history</strong></p>
  <p>Trace every deployment, investigate recurring failures and verify the event chain.</p>
  <p>
    <a href="https://rackledger.ahmershah.dev/">Live demo</a> &nbsp;&middot;&nbsp;
    <a href="https://ahmershahdev.github.io/ahmershahdev/projects/rackledger/">Project page</a> &nbsp;&middot;&nbsp;
    <a href="https://github.com/ahmershahdev/rackledger/wiki">Documentation</a> &nbsp;&middot;&nbsp;
    <a href="https://github.com/ahmershahdev/rackledger/releases/latest">Latest release</a> &nbsp;&middot;&nbsp;
    <a href="docs/roadmap.md">Roadmap</a>
  </p>
  <a href="https://github.com/ahmershahdev/rackledger/actions/workflows/ci.yml"><img src="https://github.com/ahmershahdev/rackledger/actions/workflows/ci.yml/badge.svg?branch=main" alt="CI"></a>
  <a href="https://github.com/ahmershahdev/rackledger/releases/latest"><img src="https://img.shields.io/github/v/release/ahmershahdev/rackledger?color=3b6145" alt="Release"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-Apache%202.0-3b6145" alt="Apache 2.0 license"></a>
  <a href="docs/release-audit.md"><img src="https://img.shields.io/badge/branch%20coverage-100%25-3b6145" alt="100% measured branch coverage"></a>
</div>

RackLedger is a deployment history service for infrastructure operators. It records who deployed what to which machine, execution steps, durations, outcomes and errors. A microversioned API, command line and OpenStackClient extension make the history accessible across deployment tools.

## Preview

<table>
  <tr>
    <th width="50%">Deployment overview</th>
    <th width="50%">Deployment detail</th>
  </tr>
  <tr>
    <td><a href="docs/media/overview.png"><img src="docs/media/overview.png" width="100%" alt="Deployment metrics, filter controls and run history"></a></td>
    <td><a href="docs/media/deployment.png"><img src="docs/media/deployment.png" width="100%" alt="Deployment metadata, verified event chain and execution steps"></a></td>
  </tr>
  <tr>
    <th>Mobile workspace</th>
    <th>Project and setup guide</th>
  </tr>
  <tr>
    <td align="center"><a href="docs/media/mobile.png"><img src="docs/media/mobile.png" width="225" alt="Mobile dashboard with responsive status filter"></a></td>
    <td><a href="docs/media/about.png"><img src="docs/media/about.png" width="100%" alt="About RackLedger and local installation instructions"></a></td>
  </tr>
</table>

[Narrated walkthrough (1:47)](https://ahmershahdev.github.io/ahmershahdev/projects/rackledger/walkthrough-720.mp4) · [Case study (6 min)](https://ahmershahdev.github.io/ahmershahdev/projects/rackledger/case-study.html) · [Engineering article (7 min)](https://ahmershahdev.github.io/ahmershahdev/projects/rackledger/article.html) · [Artifact Hub container package](https://artifacthub.io/packages/container/rackledger/rackledger)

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

RackLedger includes a Flask dashboard, deployment API, Python client, and cliff command line. Explore the seeded sample workspace using Python 3.12 or newer.

```sh
git clone https://github.com/ahmershahdev/rackledger.git
cd rackledger
python -m pip install -e ".[dev]"
rackledger-serve
```

Open http://localhost:8000. By default the local service uses SQLite and loads sample deployments. The public dashboard only exposes the reserved demo project. The authenticated API supports PostgreSQL for production.

### Docker image

The versioned image is published in GitHub Container Registry. Run the isolated sample dashboard:

```sh
docker run --rm -p 127.0.0.1:8000:8000 ghcr.io/ahmershahdev/rackledger:v1.0.2
```

Use Docker Compose with PostgreSQL for persistent workspaces.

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

The complete roadmap is verified, including the million-event PostgreSQL benchmark. [Release v1.0.2](https://github.com/ahmershahdev/rackledger/releases/tag/v1.0.2) includes a checksummed Linux AMD64 Docker image archive and a signed, versioned GHCR image. Download the archive and checksum, run `sha256sum -c rackledger-v1.0.2-linux-amd64.tar.gz.sha256`, then import it with `docker load -i rackledger-v1.0.2-linux-amd64.tar.gz`.

| Milestone | Target | Result |
|---|---|---|
| M1 MVP: servers, deployments and history | 2027-02-28 | Record a deployment with its steps and read it back through the API and one command. |
| M2 Microversions, policy and authentication | 2027-03-28 | The API behaves like an OpenStack service. |
| M3 OpenStackClient plugin and importers | 2027-04-25 | Use it from the tools operators already have. |
| M4 Analysis and integrity | 2027-05-23 | Answers, not only records. |
| M5 Documentation and v1.0.0 | 2027-06-20 | Ready for someone else to run. |

## Technology stack

| Layer | Technologies |
|---|---|
| Web and HTTP | Python 3.12+, Flask, Jinja, Waitress |
| Data | SQLAlchemy, PostgreSQL, SQLite, Alembic |
| OpenStack conventions | oslo.config, oslo.policy, API microversions, Keystone middleware |
| Operator tools | osc-lib, cliff, Python client, shell emitter, Ansible callback |
| Operations | Docker Compose, Prometheus metrics, signed webhook outbox |
| Quality | tox, stestr, coverage.py, Playwright, Ruff, Sphinx, GitHub Actions |

## Architecture

```mermaid
flowchart LR
    Browser["Dashboard"]
    Clients["CLI / Python client / OpenStackClient"]
    Producers["Shell / Ansible"]
    Edge["HTTPS / Cloudflare"]
    API["Flask HTTP API & dashboard"]
    Policy["Token / Keystone / oslo.policy"]
    Service["State machine / idempotent ingest / analytics"]
    DB[("PostgreSQL / SQLite")]
    Admin["Management CLI / Ironic importer"]
    Outbox["Signed webhook delivery"]
    Browser --> Edge --> API
    Clients --> API
    Producers --> API
    API --> Policy --> Service
    Service --> DB
    Admin --> Service
    Admin --> DB
    DB --> Outbox
```

### Entity relationships

```mermaid
erDiagram
    SERVER ||--o{ DEPLOYMENT : records
    DEPLOYMENT ||--o{ STEP : executes
    DEPLOYMENT ||--o{ EVENT : contains
    DEPLOYMENT ||--o{ ARCHIVED_EVENT : archives
    SERVER ||--o{ IRONIC_HISTORY : imports
    DEPLOYMENT ||--o| WEBHOOK_DELIVERY : queues
    SERVER {
        string id PK
        string project
        string name
        datetime created
    }
    DEPLOYMENT {
        string id PK
        string server_id FK
        string project
        string image
        string actor
        string source
        string state
        datetime started
        datetime finished
        int event_count
        string head_hash
        bool archived
    }
    STEP {
        string id PK
        string deployment_id FK
        int order
        string name
        string state
        int duration
        text error
    }
    EVENT {
        string id PK
        string project PK
        string deployment_id FK
        int sequence
        string kind
        json payload
        datetime recorded
        string previous_hash
        string digest
    }
    ARCHIVED_EVENT {
        string id PK
        string project PK
        string deployment_id FK
        int sequence
        string kind
        json payload
        datetime recorded
        string previous_hash
        string digest
    }
    IRONIC_HISTORY {
        string id PK
        string project PK
        string server_id FK
        string node
        string severity
        text message
        datetime created
    }
    WEBHOOK_DELIVERY {
        string id PK
        string deployment_id FK
        string project
        json payload
        int attempts
        datetime next_attempt
        datetime delivered
    }
    FAILURE_GROUP {
        string project PK
        string fingerprint PK
        text message
        int count
        datetime first_seen
        datetime last_seen
    }
    RATE_BUCKET {
        string key PK
        int window PK
        int count
    }
```

Failure groups aggregate normalized errors within a project. Rate buckets track bounded request counts. Both are independent tables; project isolation is enforced in the service and policy layers.

### Deployment lifecycle

```mermaid
stateDiagram-v2
    [*] --> queued
    queued --> running
    queued --> cancelled
    running --> succeeded
    running --> failed
    running --> cancelled
    succeeded --> [*]
    failed --> [*]
    cancelled --> [*]
```

Every event points to the preceding SHA-256 digest; the deployment retains its event count and head hash. The verification command checks hot and archived chains.

## Out of scope

Deploying servers, monitoring live hardware, rack diagrams, billing.

## License

[Apache-2.0](LICENSE).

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

## Container discovery

The public OCI repository is `oci://ghcr.io/ahmershahdev/rackledger`. The [Artifact Hub container package](https://artifacthub.io/packages/container/rackledger/rackledger) displays the Signed and Verified Publisher badges. Release images include keyless Sigstore signatures. See the [container package guide](docs/artifacthub/README.md) for installation, screenshots, release history and signature verification.

The repository owner can publish the standard Artifact Hub ownership metadata using the [Verify Artifact Hub publisher workflow](https://github.com/ahmershahdev/rackledger/actions/workflows/artifacthub.yml) and the repository ID assigned by Artifact Hub.

## Source mirrors

GitHub is the canonical repository for the source, wiki, signed container images and release archives. The following repositories preserve its main-branch history and version tags.

- [GitLab](https://gitlab.com/ahmershahdev/rackledger)
- [Codeberg](https://codeberg.org/ahmershahdev/rackledger)
- [Bitbucket](https://bitbucket.org/ahmershahdev/rackledger)
