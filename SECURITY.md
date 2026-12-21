# Security policy

RackLedger supports the latest published 1.x release.

Report suspected vulnerabilities privately using
[GitHub private vulnerability reporting](https://github.com/ahmershahdev/rackledger/security/advisories/new)
or email support@ahmershah.dev. Include the affected version, reproduction
steps, expected behavior and potential impact. Use synthetic records and omit
credentials or private deployment data. Allow the maintainer time to investigate
and prepare a fix before public disclosure.

Use HTTPS, PostgreSQL, a persistent random signing key and scoped token
configuration for authenticated deployments. Keep your database backed up and
restrict database and migration access. See the
[security review](docs/security.md) for the implemented controls and their
operational assumptions.
