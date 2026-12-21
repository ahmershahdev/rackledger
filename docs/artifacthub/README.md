# RackLedger

Auditable server deployment history for infrastructure operators. Record deployments, investigate recurring failures, compare step durations and verify the append-only event chain.

[Live demo](https://rackledger.ahmershah.dev/) · [Source and architecture](https://github.com/ahmershahdev/rackledger) · [Documentation](https://github.com/ahmershahdev/rackledger/wiki) · [Releases](https://github.com/ahmershahdev/rackledger/releases)

## Screenshots

| Deployment overview | Deployment detail |
| --- | --- |
| ![Deployment overview](https://raw.githubusercontent.com/ahmershahdev/rackledger/v1.0.1/docs/media/overview.png) | ![Deployment steps and integrity](https://raw.githubusercontent.com/ahmershahdev/rackledger/v1.0.1/docs/media/deployment.png) |
| **Mobile workspace** | **Project and setup guide** |
| ![Mobile dashboard](https://raw.githubusercontent.com/ahmershahdev/rackledger/v1.0.1/docs/media/mobile.png) | ![Setup guide](https://raw.githubusercontent.com/ahmershahdev/rackledger/v1.0.1/docs/media/about.png) |

## Features

- Microversioned REST API, project-scoped token authentication and role-based access.
- Idempotent event ingest, explicit state transitions and SHA-256 integrity verification.
- Failure grouping, step timing, retention, webhooks and Prometheus metrics.
- OpenStackClient extension, Python client and Ironic history importer.
- Responsive dashboard with an isolated sample workspace.

## Installation

The Linux AMD64 image is available on GitHub Container Registry. Start the sample dashboard with Docker.

```sh
docker pull ghcr.io/ahmershahdev/rackledger:v1.0.2
docker run --rm --read-only --tmpfs /tmp --cap-drop ALL \
  --security-opt no-new-privileges \
  -p 127.0.0.1:8000:8000 ghcr.io/ahmershahdev/rackledger:v1.0.2
```

Open [http://localhost:8000](http://localhost:8000). The demonstration database is temporary. For persistent operation, use PostgreSQL and follow the [configuration and deployment guide](https://github.com/ahmershahdev/rackledger/wiki). Set a unique session secret, configure project-specific token digests and use HTTPS.

## Verify the image

Install [Cosign](https://docs.sigstore.dev/cosign/system_config/installation/) and verify the signature issued to the RackLedger GitHub Actions release workflow.

```sh
cosign verify \
  --certificate-identity https://github.com/ahmershahdev/rackledger/.github/workflows/release.yml@refs/tags/v1.0.2 \
  --certificate-oidc-issuer https://token.actions.githubusercontent.com \
  ghcr.io/ahmershahdev/rackledger:v1.0.2
```

Use the verified SHA-256 image digest when pinning a deployment. The [GitHub release](https://github.com/ahmershahdev/rackledger/releases/tag/v1.0.2) also provides a checksummed offline image archive.

## Changelog

### v1.0.2

- Adds keyless release image signing and verification.
- Adds a container catalog guide with screenshots, installation and release history.

### v1.0.1

- Themes native filter controls and refreshes dashboard documentation.
- Publishes OCI discovery metadata and supports a non-root standalone demo.
- Completes browser, security, Docker and multi-user verification.

### v1.0.0

- Initial stable release with the deployment API, dashboard, CLI, integrity verification and PostgreSQL support.

[Full release history](https://github.com/ahmershahdev/rackledger/releases)

## Maintainer and license

Ahmer Shah · [ahmershah.dev](https://ahmershah.dev/) · [support@ahmershah.dev](mailto:support@ahmershah.dev)

[Apache-2.0](https://github.com/ahmershahdev/rackledger/blob/main/LICENSE) · [Security policy](https://github.com/ahmershahdev/rackledger/blob/main/SECURITY.md)
