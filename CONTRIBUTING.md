# Contributing to RackLedger

Read [the project brief](AGENTS.md) and [roadmap](docs/roadmap.md). Follow the
[code of conduct](CODE_OF_CONDUCT.md).

1. Create a focused branch from an up-to-date `main`.
2. Set up Python 3.12 or newer and install the development dependencies.

   ```console
   python -m pip install -e ".[dev]"
   tox
   ```

3. Add regression tests for behavioral changes. Use local fixtures for external
   integrations and a disposable PostgreSQL test database for database tests.
4. Run lint, tests and the Sphinx build through tox before pushing. For browser
   or infrastructure changes, also run the audit described in
   [release verification](docs/release-audit.md).
5. Open a focused pull request. Use an imperative commit message, describe
   behavior and test results, and resolve review threads before squash merging.

Do not commit credentials, private deployment records or local configuration.
Report security findings through [SECURITY.md](SECURITY.md).
