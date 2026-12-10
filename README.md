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

## Status

Planning. No code yet. The tasks for each milestone are in [docs/roadmap.md](docs/roadmap.md).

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
