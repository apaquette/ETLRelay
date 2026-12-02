# v1.1.0 Release Verification

**Preparation status: Complete.** This checklist records release preparation and
separates it from TestPyPI/PyPI publication. A checked publication item must be
supported by an observed workflow or published artifact; local preparation
does not imply publication.

Ticket: [#174 — Update Documentation and Prepare v1.1.0 Release](https://github.com/apaquette/ETLRelay/issues/174).
Feature milestone: [#145 — SQL Scale and PostgreSQL Support](https://github.com/apaquette/ETLRelay/issues/145).
Release verification record: [v1.1.0 verification](docs/development/release-verification-v1.1.0.md).
Historical v1.0.0 checklist: [archived checklist](docs/development/release-checks-v1.0.0.md).

## Release contract and documentation

- [x] Package version is `1.1.0`; Python requirement is `>=3.12,<3.16`.
- [x] CPython 3.15 is declared supported and included in installed-artifact CI checks.
- [x] SQL batching defaults, empty results, schema behavior, and cleanup are documented.
- [x] SQLite and PostgreSQL cursor behavior, driver buffering, and memory limitations are documented without a bounded-memory guarantee.
- [x] PostgreSQL driver, optional installation extra, connection URL format, verified server range, representative SQL types, and limitations are documented.
- [x] Direct Python and YAML PostgreSQL examples use environment-variable connection references and no real credentials.
- [x] CLI `validate` and `run` workflows are documented for the PostgreSQL YAML example.
- [x] README, documentation homepage, getting started, YAML configuration, API docstrings, and SQL architecture documentation describe v1.1.0.
- [x] Changelog and version-specific release notes describe v1.1.0.
- [x] v1.0.0 release verification evidence is preserved as historical documentation.
- [x] YAML schema version 1 and existing unbatched SQL defaults remain compatible.

## Integrated CI baseline

The latest pre-documentation integration run is
[CI run 46758441741](https://github.com/apaquette/ETLRelay/actions/runs/46758441741)
on commit `8f5c2ec0fbeed6fde8a2121992db5c3bbc07aa62`. All ten jobs succeeded:
quality, PostgreSQL 15–18, and installed wheel/source-distribution compatibility
on Ubuntu Python 3.13, 3.14, and 3.15 plus macOS/Windows Python 3.12.

This is implementation baseline evidence and predates the documentation candidate.

## Final documentation candidate CI

[CI run 46762641175](https://github.com/apaquette/ETLRelay/actions/runs/46762641175)
passed on final documentation candidate commit
[cf4d3b39e9d99aa0afbdba8fa4a82679da40554f](https://github.com/apaquette/ETLRelay/commit/cf4d3b39e9d99aa0afbdba8fa4a82679da40554f).
All ten jobs succeeded: strict MkDocs, full tests and coverage, Ruff, formatting,
Pyright, dependency lock/audit, wheel/sdist build and metadata/content checks,
installed CLI contract, PostgreSQL 15–18 integration, and wheel/sdist compatibility
on Ubuntu Python 3.13–3.15 plus macOS/Windows Python 3.12.

- [x] Final documentation candidate: strict MkDocs, full suite/coverage, Ruff, Pyright, lock/audit, build, metadata, distribution, and CLI contract checks pass.
- [x] Final documentation candidate: PostgreSQL 15, 16, 17, and 18 integration jobs pass.
- [x] Final documentation candidate: wheel and sdist smoke tests pass on the declared Python/platform matrix.

## Publication

- [ ] TestPyPI release candidate is published and installed-package smoke tests pass.
- [ ] Reviewed release commit is promoted to `main`; production release workflow succeeds.
- [ ] PyPI contains `etlrelay==1.1.0` wheel and source distribution with verified metadata.
- [ ] GitHub release/tag `v1.1.0` references the intended release commit and uses finalized notes.
- [ ] Versioned documentation is accessible at `/ETLRelay/1.1.0/`; `latest` points to 1.1.0.
- [ ] PyPI artifacts, tag, release notes, and hosted documentation agree.

Do not create the release tag manually ahead of the existing publication
workflow. See [Release Automation](docs/development/release-automation.md).
