# RackLedger roadmap

GitHub milestones use the same names and dates. A milestone is done when every item is ticked, CI is green on `main`
and the README describes what now works.

## M1 MVP: servers, deployments and history

Target: 2027-02-28. Record a deployment with its steps and read it back through the API and one command.

- [x] Project skeleton with tox (unit, functional, pep8, docs), stestr and CI
- [x] Models and Alembic migrations, tested up and down on PostgreSQL
- [x] Register servers; create, update and finish deployments through the state machine
- [x] Append-only event ingest with idempotency keys
- [x] `GET /v1/servers/{id}/history` with filters and keyset pagination
- [x] `rackledger history list` and `rackledger history show` commands
- [x] Docker Compose with seed data

## M2 Microversions, policy and authentication

Target: 2027-03-28. The API behaves like an OpenStack service.

- [x] Microversion header, version discovery document, and a clear error for an unsupported version
- [x] One real change behind a new microversion, with tests for old and new clients
- [x] Token authentication; a Keystone middleware option
- [x] oslo.policy rules for admin, member and reader, with a test matrix per endpoint
- [x] Project isolation: one project never sees another's servers
- [x] Configuration through oslo.config with a generated sample file

## M3 OpenStackClient plugin and importers

Target: 2027-04-25. Use it from the tools operators already have.

- [x] OpenStackClient plugin: server, deployment and history commands with table, JSON and YAML output
- [x] Python client library used by the plugin, with typed results
- [x] Importer for Ironic node history through its API, safe to run again
- [x] Small event emitter for shell scripts and an Ansible callback
- [x] Functional tests that run the real CLI against the Compose stack

## M4 Analysis and integrity

Target: 2027-05-23. Answers, not only records.

- [x] Failure fingerprints and groups, with the first and last time seen
- [x] Step timing: median, p95 and change against the previous period
- [x] Hash chain with a verify command and a test that tampers with a row
- [x] Retention rules that archive before they delete, and keep the chain verifiable
- [x] Prometheus metrics and webhooks for failed deployments
- [x] Load test: one million events, with the query plans recorded

## M5 Documentation and v1.0.0

Target: 2027-06-20. Ready for someone else to run.

- [x] Sphinx docs: install, operate, API reference generated from the code, microversion history
- [x] Release notes with reno
- [x] Security review: authentication, isolation, input limits, dependency audit
- [x] Demo with seeded failures, screenshots, walkthrough video, portfolio page
- [x] Tagged release v1.0.0 with a container image


[Release v1.0.0](https://github.com/ahmershahdev/rackledger/releases/tag/v1.0.0) includes the Docker image and SHA-256 checksum.

## Post-release hardening

- [x] Complete GitHub community files with issue and pull request templates.
- [x] Run and automate the Docker, multi-user stress, browser, security and coverage audit; improve offline recovery, responsive layouts, metadata, caching, and contributor documentation.
- [x] Verify live compression negotiation, request identity encoding for private responses, and prevent stale asset caching at the edge.
- [x] Polish filter styling and portfolio documentation, and verify the v1.0.1 release image with discovery metadata.
- [x] Prepare Artifact Hub container listing documentation and sign release images with Sigstore.
- [x] Document the project with a narrated walkthrough, screenshots, an engineering article and a case study.
- [x] Prepare final source mirrors on GitLab, Codeberg and Bitbucket and document the canonical repository.
