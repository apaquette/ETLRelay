# ETLRelay v1.1.0 — SQL Batching and PostgreSQL Support

Release date: **2026-12-01**.

ETLRelay v1.1.0 adds opt-in incremental SQL result consumption and verified
PostgreSQL input/output support while preserving existing default SQL read
behavior and YAML configuration schema version 1.

## What's Changed

### Incremental SQL result batching

- Add the optional positive-integer batch_size argument to SqlSource and the
  matching optional YAML source.batch_size property.
- Preserve the existing default: when batching is omitted, a non-empty query
  result is materialized as one Arrow-backed batch.
- When enabled, yield batches containing no more than the configured row count;
  the final batch may be smaller.
- Preserve field names, ordering, data types, and nullability across batches.
  Later null-only partitions retain the established field type.
- Allow an explicit Arrow schema to establish intended types, including for
  columns that contain only null values in the first partition.
- Keep the query result and connection alive while the batched iterator is
  consumed and close them on exhaustion, failure, or generator closure.
  Consumers that stop early should explicitly close the iterator.

Batch size controls ETLRelay batch construction; it does not promise a strict
process-memory bound. SQLite fetches incrementally through its SQLAlchemy
dialect. PostgreSQL uses a named Psycopg server-side cursor when SQLAlchemy
streaming is enabled. Driver buffering, conversion overhead, row widths, and
database query plans can still use additional memory. See the
[SQL result fetching and driver buffering investigation](https://github.com/apaquette/ETLRelay/issues/168).

### PostgreSQL integration

- Add PostgreSQL support through the optional postgres package extra, using
  the synchronous Psycopg 3 driver and SQLAlchemy's postgresql+psycopg dialect.
- Verify source and sink behavior against PostgreSQL 15, 16, 17, and 18.
- Cover bound values, schema-qualified and quoted identifiers, table
  reflection, representative PostgreSQL/Arrow types, nulls, per-batch
  transactions, rollback, and connection cleanup.
- Keep SQLite as the self-contained reference SQL backend. PostgreSQL remains
  optional; SQLite users do not need to install Psycopg.

Install the base package:

~~~bash
python -m pip install etlrelay==1.1.0
~~~

Install PostgreSQL support:

~~~bash
python -m pip install 'etlrelay[postgres]==1.1.0'
~~~

Use an explicit Psycopg 3 SQLAlchemy URL:

~~~text
postgresql+psycopg://user:password@host:5432/database
~~~

Supply the actual URL through the application's environment or secret
injection mechanism, not in YAML or source control.

### Read-only SQL sources

- Validate source statements as a single read-only SELECT or supported
  set-operation query, including nested prohibited operations.
- Back structural validation with PostgreSQL read-only transactions and
  SQLite PRAGMA query_only, restoring SQLite connection state before returning
  it to the pool.
- Fail closed for SQL source dialects other than SQLite and PostgreSQL.

This is a structural policy plus database-level enforcement, not a complete
SQL sandbox or authorization system. Applications must still use least-
privilege database accounts and assess called SQL functions for side effects.
Applications that used SqlSource to execute statements with side effects must
move that work to an explicit database/application operation.

### Python compatibility

ETLRelay supports CPython 3.12–3.15 (>=3.12,<3.16). CPython 3.12 remains the
default development interpreter. The full suite and quality checks run on
Ubuntu/Python 3.12; CI also installs and smoke-tests both the wheel and source
distribution on Ubuntu/Python 3.13, 3.14, and 3.15, and macOS/Windows Python
3.12. This matrix is a set of verified combinations, not every OS/Python pairing.

### Configuration and examples

- Retain YAML configuration schema version 1.
- Add a Python PostgreSQL pipeline and a YAML pipeline with optional batching.
- Document pre-created tables, environment-variable connection references,
  and CLI validation/execution.
- Extend API, SQL architecture, compatibility, and configuration references.

## Upgrading

Applications upgrading from v1.0.1 do not need a Python or YAML migration.
Existing SqlSource calls and YAML documents retain their previous behavior
when batch_size is omitted. PostgreSQL is opt-in; install the extra only when
using that backend.

The SQL source's read-only policy is an intentional tightening: it is designed
for reading query results, not executing data-changing or session-control
statements. Use SqlSink for supported append-only writes or perform other
database operations explicitly in application code.

## Known limitations

- A large query result still requires memory in the default, unbatched mode.
- Batching does not guarantee a universal memory bound; server-side execution
  may require database memory or temporary storage.
- PostgreSQL type verification is representative, not exhaustive. Arrays,
  JSON/JSONB, UUID, enums, network, interval, and custom types are not in the
  verified conversion set.
- PostgreSQL support is verified with Psycopg 3 and PostgreSQL 15–18; other
  PostgreSQL drivers and other SQLAlchemy dialects are not verified.
- SQL sinks append into existing compatible tables. They do not create or
  migrate tables, replace data, or provide pipeline-wide transactions.
- Each non-empty sink batch has its own transaction. Earlier committed
  batches remain committed if a later batch fails.
- SQL connection URLs and credentials must be supplied securely by the
  application. The optional driver extra does not configure databases or
  credentials.

## Release verification

Release preparation and candidate gates are tracked in RELEASE_CHECKS.md and
the v1.1.0 verification record. Package publication and hosted documentation
deployment are separate operations and must be confirmed through their
workflows before being claimed as complete.
