# RackLedger roadmap

GitHub milestones use the same names and dates. A milestone is done when every item is ticked, CI is green on `main`
and the README describes what now works.

## M1 MVP: servers, deployments and history

Target: 2027-02-28. Record a deployment with its steps and read it back through the API and one command.

- [ ] Project skeleton with tox (unit, functional, pep8, docs), stestr and CI
- [ ] Models and Alembic migrations, tested up and down on PostgreSQL
- [ ] Register servers; create, update and finish deployments through the state machine
- [ ] Append-only event ingest with idempotency keys
- [ ] `GET /v1/servers/{id}/history` with filters and keyset pagination
- [ ] `rackledger history list` and `rackledger history show` commands
- [ ] Docker Compose with seed data

## M2 Microversions, policy and authentication

Target: 2027-03-28. The API behaves like an OpenStack service.

- [ ] Microversion header, version discovery document, and a clear error for an unsupported version
- [ ] One real change behind a new microversion, with tests for old and new clients
- [ ] Token authentication; a Keystone middleware option
- [ ] oslo.policy rules for admin, member and reader, with a test matrix per endpoint
- [ ] Project isolation: one project never sees another's servers
- [ ] Configuration through oslo.config with a generated sample file

## M3 OpenStackClient plugin and importers

Target: 2027-04-25. Use it from the tools operators already have.

- [ ] OpenStackClient plugin: server, deployment and history commands with table, JSON and YAML output
- [ ] Python client library used by the plugin, with typed results
- [ ] Importer for Ironic node history through its API, safe to run again
- [ ] Small event emitter for shell scripts and an Ansible callback
- [ ] Functional tests that run the real CLI against the Compose stack

## M4 Analysis and integrity

Target: 2027-05-23. Answers, not only records.

- [ ] Failure fingerprints and groups, with the first and last time seen
- [ ] Step timing: median, p95 and change against the previous period
- [ ] Hash chain with a verify command and a test that tampers with a row
- [ ] Retention rules that archive before they delete, and keep the chain verifiable
- [ ] Prometheus metrics and webhooks for failed deployments
- [ ] Load test: one million events, with the query plans recorded

## M5 Documentation and v1.0.0

Target: 2027-06-20. Ready for someone else to run.

- [ ] Sphinx docs: install, operate, API reference generated from the code, microversion history
- [ ] Release notes with reno
- [ ] Security review: authentication, isolation, input limits, dependency audit
- [ ] Demo with seeded failures, screenshots, walkthrough video, portfolio page
- [ ] Tagged release v1.0.0 with a container image
