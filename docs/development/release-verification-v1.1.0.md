# v1.1.0 Release Verification — Preparation Complete

Target: **ETLRelay v1.1.0 — SQL Batching and PostgreSQL Support**.
Documentation/release-preparation ticket: [#174](https://github.com/apaquette/ETLRelay/issues/174).
Feature parent: [#145](https://github.com/apaquette/ETLRelay/issues/145).

**Preparation status: Complete. Publication status: Pending.**

This record distinguishes verified implementation evidence from release-
candidate checks and publication steps. The historical v1.0.0 record and
checklist remain preserved.

## Release scope

- [x] Opt-in SQL result batching preserves the existing unbatched default.
- [x] Canonical Arrow schema behavior across batches, including null-only later partitions and explicit schema for initially null columns.
- [x] Result/connection cleanup on exhaustion, failure, and early generator closure.
- [x] PostgreSQL source/sink integration using optional Psycopg 3.
- [x] PostgreSQL server versions 15–18 represented in CI.
- [x] Read-only structural SQL source validation and database-level enforcement for SQLite and PostgreSQL.
- [x] CPython 3.15 supported in package metadata and installed wheel/sdist CI compatibility checks.
- [x] YAML schema version 1 retained; existing SQL behavior without batch_size preserved.

## Integrated implementation CI

The latest integrated implementation run before the documentation and version
metadata changes is
[CI run 46758441741](https://github.com/apaquette/ETLRelay/actions/runs/46758441741)
on commit 8f5c2ec0fbeed6fde8a2121992db5c3bbc07aa62. All ten jobs completed
successfully: quality, PostgreSQL 15–18, wheel/sdist compatibility smoke tests
on Ubuntu Python 3.13–3.15, and macOS/Windows Python 3.12.

The full pytest suite runs in the Ubuntu/Python 3.12 quality job; the
compatibility jobs are installed-artifact smoke tests, not full test-suite
runs on every target.

## Final documentation candidate CI

[CI run 46762641175](https://github.com/apaquette/ETLRelay/actions/runs/46762641175)
passed on commit
[cf4d3b39e9d99aa0afbdba8fa4a82679da40554f](https://github.com/apaquette/ETLRelay/commit/cf4d3b39e9d99aa0afbdba8fa4a82679da40554f).
All ten jobs succeeded: the quality job (strict MkDocs, 941 tests with coverage,
Ruff, formatting, Pyright, dependency checks, wheel/sdist builds, metadata,
content and installed CLI checks), PostgreSQL 15–18, and wheel/sdist compatibility
on Ubuntu Python 3.13, 3.14, 3.15 plus macOS/Windows Python 3.12. The full suite
runs on Python 3.12; the other matrix jobs verify installed distributions.

## Driver buffering evidence

The [SQL result-fetching investigation in #168](https://github.com/apaquette/ETLRelay/issues/168)
records an experiment with SQLite and PostgreSQL/Psycopg 3 and inspection of
SQLAlchemy 2.1.6/2.1.8 textual-SQL paths.

- SQLite's SQLAlchemy dialect retrieves rows incrementally and does not use
  server-side cursors.
- PostgreSQL's default Psycopg cursor is client-side; enabling SQLAlchemy
  streaming selects a named Psycopg ServerCursor in the tested setup.
- Application partitions of 8, 8, 8, and 1 for a 25-row query were explicitly
  requested using Result.partitions(8). The PostgreSQL experiment did not
  instrument Psycopg fetchmany calls.
- The investigation did not measure process or server memory. Query plans may
  materialize sort, aggregate, or join results, so batch_size is not described
  as a universal memory bound.

## Python compatibility

Package metadata declares requires-python = ">=3.12,<3.16".
CPython 3.12 remains the default development interpreter. The integrated CI
baseline above successfully ran both-artifact smoke tests on Ubuntu/Python
3.15. The full test suite is not duplicated across every compatibility target.

## Documentation and release metadata

- [x] README and documentation homepage updated for v1.1.0.
- [x] SQL architecture and YAML configuration references updated.
- [x] Source API docstring documents batching and buffering limitations.
- [x] Python direct-use and YAML PostgreSQL examples prepared with environment-variable connection references.
- [x] CLI validation/execution examples prepared.
- [x] Changelog and v1.1.0 release notes prepared.
- [x] Active release checklist updated; v1.0.0 checklist archived without rewriting its evidence.
- [x] MkDocs navigation includes the current release notes and verification record.
- [x] Strict MkDocs build on the final documentation candidate.
- [x] Final documentation-candidate CI run and all declared matrix jobs.

## Publication handoff

Complete the remaining checks in the root RELEASE_CHECKS.md, then follow the
existing workflow:

1. Verify the final candidate through CI and the manually triggered TestPyPI workflow.
2. Review the TestPyPI installed-package smoke result.
3. Promote the reviewed release source to main.
4. Allow the existing production workflow to publish PyPI artifacts, create the
   matching GitHub tag/release, and deploy versioned documentation.
5. Verify the PyPI files, v1.1.0 release/tag, and /ETLRelay/1.1.0/ hosted
   documentation before recording publication as complete.

No TestPyPI/PyPI publication, GitHub release/tag, or versioned documentation
deployment is claimed by this preparation record.
