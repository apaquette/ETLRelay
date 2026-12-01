# SQL Source and Sink

## Purpose

`SqlSource` and `SqlSink` connect database I/O to ETLRelay's existing `Source` and `Sink` contracts. They are separate from `FileSource`, `FileSink`, the filesystem protocol, and file-format readers/writers. SQL components exchange the same Arrow-backed `Batch` representation used by the rest of the pipeline.

```mermaid
flowchart LR
    DB[(SQL database)] --> SqlSource[SqlSource]
    SqlSource --> Batch[Batch]
    Batch --> Pipeline["Processor(s) / Pipeline"]
    Pipeline --> SqlSink[SqlSink]
    SqlSink --> DB2[(SQL database table)]
```

A SQL engine is created and owned by the caller. ETLRelay borrows the engine to obtain connections and transactions; it does not dispose the caller's engine.

## Public API

```python
SqlSource(
    engine,
    query,
    *,
    parameters=None,
    batch_size=None,
    schema=None,
)

SqlSink(
    engine,
    table_name,
    *,
    schema=None,
)
```

See the [API Reference](../api-reference.md) for the generated public signatures and parameter types.

### `SqlSource`

`SqlSource` accepts either caller-authored SQL text (`str`) or a SQLAlchemy
Core `Select` expression. This preserves existing SQL text callers while
allowing applications to construct query structure with SQLAlchemy. SQLAlchemy
`Select` expressions are intended for direct Python use; YAML configuration
continues to accept SQL text only.

Optional `parameters` supplies a mapping of values that SQLAlchemy binds
separately from the SQL statement. Use named bind parameters for values in
SQL text:

```python
source = SqlSource(
    engine,
    "SELECT id, amount FROM orders WHERE status = :status ORDER BY id",
    parameters={"status": "ready"},
)
```

The same separation applies to SQLAlchemy Core expressions:

```python
from sqlalchemy import bindparam, select

query = (
    select(orders.c.id, orders.c.amount)
    .where(orders.c.status == bindparam("status"))
    .order_by(orders.c.id)
)

source = SqlSource(
    engine,
    query,
    parameters={"status": "ready"},
)
```

Do not build value predicates using f-strings, string concatenation, or other
interpolation of untrusted values. Once a value has been incorporated into SQL
text, parsing cannot reliably determine whether it was intended as SQL syntax
or was injected. Raw SQL passed to `SqlSource` is trusted query structure,
not a sanitization interface.

SQL identifiers, such as table names and column names, cannot be supplied as
ordinary bound values. When selecting identifiers dynamically, choose
SQLAlchemy table/column objects from an application-controlled allowlist:

```python
approved_tables = {
    "orders": orders_table,
    "customers": customers_table,
}

selected_table = approved_tables[requested_table]
query = select(selected_table.c.id)
source = SqlSource(engine, query)
```

The allowlist determines which identifiers the application permits. SQLAlchemy
quotes identifiers for the selected dialect, but quoting by itself does not
authorize access to a table or column.

#### Structural read-only policy

At construction, `SqlSource` validates the query using SQLGlot and the parser
dialect corresponding to the supplied SQLAlchemy engine. The supported
SQLAlchemy dialects are SQLite and PostgreSQL. An unsupported dialect, a
parser failure, or a query containing more than one statement fails closed
before query execution.

The policy permits a single read-only `SELECT` or set-operation query,
including common table expressions (ordinary and recursive), joins,
subqueries, unions/intersections/other set operations, aggregates, window
functions, bound parameters, and quoted or schema-qualified identifiers.

It rejects root statements other than permitted SELECT structures and
prohibited operations nested inside them. This includes INSERT, UPDATE,
DELETE, MERGE, DDL, data-modifying CTEs, SELECT INTO, row-locking clauses,
transaction-management statements, and session/database configuration
commands such as SET and PRAGMA. The policy is applied to SQLAlchemy
`Select` expressions as well as SQL text, including their textual SQL
fragments.

SQLGlot is used to inspect query structure against this application-defined
policy. It is not the authoritative database syntax validator, an SQL
sanitizer, an injection detector, or a complete SQL sandbox. The database
still validates actual syntax, object existence, permissions, and execution
semantics. A syntactically valid SELECT may also call a database function with
side effects; ETLRelay does not inspect or certify function or stored-procedure
implementations.

#### Database-level read-only enforcement

Structural validation is backed by database-level restrictions for the
supported dialects:

- **PostgreSQL:** each source query runs in a transaction configured with
  SQLAlchemy's PostgreSQL `postgresql_readonly=True` execution option before
  the transaction begins. PostgreSQL rejects ordinary data-modifying
  statements that reach that transaction.
- **SQLite:** `SqlSource` reads the connection's existing
  `PRAGMA query_only` value, enables `query_only` before executing the
  query, and restores the original value during cleanup. If restoration
  fails, the SQLAlchemy connection is invalidated rather than returned to
  the pool in an unknown state.

SQLite's `PRAGMA query_only` is a connection-level guard against ordinary
database writes; it is not equivalent to opening the database file with
filesystem-level read-only permissions and should not be treated as the
database authorization boundary. Use operating-system file permissions as
an additional control where appropriate.

These protections do not replace database least privilege. Configure database
accounts with access only to the schemas, tables, and views required by the
application. Applications remain responsible for authorization to sensitive
records and for evaluating any SQL functions that may have external side
effects.

Optional `batch_size` enables incremental result consumption with batches
no larger than the configured positive row count. When `batch_size` is
omitted, the complete result is materialized as one batch. An optional
`schema` establishes the canonical Arrow schema; when omitted, the schema
is inferred using the source's normal contract.

When a positive `batch_size` is configured, `SqlSource.read()` enables
SQLAlchemy result streaming with `yield_per` and yields batches bounded by
that row count. The result and connection remain open while the iterator is
consumed and are closed on completion, early termination, or failure. This is
cursor-based result streaming, not keyset pagination or a guarantee that
every database dialect uses server-side cursors. A query returning no rows
produces an empty iterable, not a zero-row batch. Duplicate result-column
names are rejected because conversion through row mappings would otherwise
make the result ambiguous. Arrow itself can represent duplicate field names.

`SqlSource` closes its SQLAlchemy result after retrieving rows, including
when result validation or iteration fails. SQLite connection state is restored
before a connection is returned to the pool; if it cannot be restored, the
connection is invalidated. PostgreSQL transactions are completed by the
transaction context. The caller's engine remains open and is never disposed
by `SqlSource`.

### `SqlSink`

`SqlSink` reflects a destination table that must already exist and inserts incoming rows into it. Its supported behavior is **append only**. It does not create a table, replace a table, update or upsert existing rows, delete rows, or migrate a schema.

The names supplied by `table_name` and optional `schema` are passed to SQLAlchemy's table-reflection/insert APIs. SQLAlchemy handles dialect-specific identifier quoting for those table operations. These values are identifiers, not query-value parameters. For identifiers that originate from outside the application, validate or allowlist them before constructing the component.

Each incoming batch must have unique column names, and every batch column must match a column in the reflected destination table. Unknown target columns and duplicate batch column names raise `ValueError`. Destination columns omitted from a batch must be nullable, have a database default, or otherwise be satisfied by the database; database constraint violations propagate from SQLAlchemy/the driver.

```python
sink = SqlSink(engine, "processed_orders")
sink.write(batches)
```

The call above illustrates the API shape only; it assumes that `processed_orders` already exists and that each batch has compatible destination columns.

## Resource ownership and cleanup

The application creates the engine and remains responsible for its lifecycle, including `engine.dispose()` when the application no longer needs it.

- `SqlSource` obtains a connection for the query and closes the result and connection when reading completes or raises.
- `SqlSink` opens a transaction for each non-empty batch using SQLAlchemy's transaction context. The context commits on success and rolls back the current batch on an exception.
- ETLRelay does not close or dispose the engine passed to either component.

A typical application can share one engine between a source and a sink, including components in one pipeline, then dispose it once the pipeline and any verification queries are complete.

A configured pipeline instead uses the shared SQL engine factory.
`PipelineBuilder.close()` is responsible for releasing the engines
owned by that factory after the pipeline has finished.

## Batching, cursor behavior, and memory

`batch_size` is an opt-in row limit for each ETLRelay batch. It must be a
positive integer. With the option omitted or set to `null`, `SqlSource` keeps
the original behavior and materializes all rows from a non-empty query into
one batch. When enabled, the source requests SQLAlchemy streaming and explicitly
partitions the result into groups of at most the configured size. The last
batch may be smaller.

The driver investigation in [issue #168](https://github.com/apaquette/ETLRelay/issues/168)
distinguishes the DBAPI cursor, result fetching, and application-level
partitioning:

| Backend and mode | Observed cursor/fetch behavior | What it establishes |
|---|---|---|
| SQLite | SQLAlchemy's SQLite dialect fetches incrementally; no server-side cursor is available. | Application partitions can be consumed incrementally. |
| PostgreSQL default | Psycopg 3 uses a normal client-side cursor. | The driver may buffer the result client-side even when ETLRelay partitions rows into smaller batches. |
| PostgreSQL with batching | SQLAlchemy streaming selects a named Psycopg 3 `ServerCursor`. | Server-side cursor use reduces client-side buffering for the tested configuration. |

For the tested PostgreSQL setup, the 25-row experiment used explicit
`Result.partitions(8)` calls and observed application groups of 8, 8, 8, and 1.
Those group sizes demonstrate application partitioning, not DBAPI
`fetchmany()` sizes. The PostgreSQL experiment inspected the named cursor type
but did not instrument Psycopg's individual fetch calls. SQLite cursor
instrumentation did record its `fetchmany()` behavior.

SQLAlchemy's examined 2.1.6 and 2.1.8 textual-SQL paths do not automatically
apply the `yield_per` result buffer to a textual result in the way the
high-level connection option may suggest. ETLRelay therefore supplies the
partition size explicitly rather than relying on an implicit
`Result.partitions()` default.

These findings do **not** establish a strict process-memory bound. Batching
limits the number of rows held in each ETLRelay `Batch`; driver behavior,
row widths, conversion overhead, and database query plans can require
additional memory. A PostgreSQL server-side cursor does not prevent the
database from using memory or temporary storage for sorting, aggregation,
joins, or other operations. The investigation did not measure process or
server memory. Do not interpret `batch_size` as keyset pagination, constant
memory, or a guarantee that every database dialect streams server-side.

When a batched iterator is not consumed to exhaustion, explicitly close it
(or ensure its generator is closed) so the result and connection are released.
The supplied SQLAlchemy engine remains owned by the application.

## Database support

The SQL components accept a SQLAlchemy `Engine`. The connection URL selects
the SQLAlchemy dialect and DBAPI driver. ETLRelay currently has automated
integration coverage for SQLite and PostgreSQL:

| Database | SQLAlchemy dialect / driver | Tested server versions | Verification |
| --- | --- | --- | --- |
| SQLite | `sqlite+pysqlite` / Python's SQLite driver | SQLite supplied by the test runtime | Shared SQL source and sink integration tests, plus the SQL round-trip test |
| PostgreSQL | `postgresql+psycopg` / Psycopg 3 (synchronous) | PostgreSQL 15, 16, 17, and 18 | Shared SQL source and sink integration tests, PostgreSQL-specific tests, and the SQL round-trip test |

SQLite remains the self-contained reference backend. Its real-database
unit tests verify `query_only` write rejection, state restoration, pooled
connection reuse, and cleanup failure handling. PostgreSQL 15 is the baseline
for the PostgreSQL integration matrix; CI also verifies PostgreSQL 16–18,
including source-level read-only transaction enforcement. These results
establish the tested combinations above, not universal compatibility with
every SQLAlchemy dialect, server version, driver, or database type. Other
database backends fail closed in `SqlSource` until they have explicit parser
and execution-enforcement support.

### PostgreSQL installation

The PostgreSQL driver is an optional dependency. Install the `postgres` extra
from an ETLRelay release that includes PostgreSQL support:

```bash
python -m pip install "ETLRelay[postgres]"
```

In a development checkout, synchronize the project with the optional extra:

```bash
uv sync --extra postgres
```

The extra currently installs `psycopg[binary]>=3.3.6,<4`. ETLRelay uses the
synchronous Psycopg 3 driver through SQLAlchemy's `postgresql+psycopg`
dialect. Psycopg 2 and alternative PostgreSQL drivers are not part of the
verified integration.

A SQLAlchemy connection URL has this form:

```text
postgresql+psycopg://user:password@host:5432/database
```

Keep credentials in the application's secret/configuration mechanism rather
than committing them to source control. For integration tests, provide
`ETLRELAY_TEST_POSTGRES_URL` pointing to a disposable PostgreSQL database.
The PostgreSQL CI job provisions its own service container and runs the SQL
integration tests against each server version in the matrix.

### Verified PostgreSQL data types

The integration tests exercise representative conversions in both directions:
PostgreSQL result values into Arrow through `SqlSource`, and Arrow values into
PostgreSQL columns through `SqlSink`.

| PostgreSQL type / test value | Arrow representation verified |
| --- | --- |
| `SMALLINT`, `INTEGER`, `BIGINT` | `int64` |
| `REAL`, `DOUBLE PRECISION` | `float64` |
| `NUMERIC(7, 2)` | Decimal type with scale 2 |
| `BOOLEAN` | `bool` |
| `TEXT`, `VARCHAR(20)` | `string` |
| `DATE` | `date32` |
| `TIME` | `time64` |
| `TIMESTAMP` | Timestamp without a timezone |
| `TIMESTAMPTZ` | Timezone-aware timestamp |
| A typed SQL `NULL` / nullable integer value | Arrow null value |

This is a representative test set, not a claim that every precision, scale,
timezone, temporal range, PostgreSQL extension type, or SQL type is supported.
Types not covered by these tests—including arrays, JSON/JSONB, UUID, enums,
network types, intervals, and custom types—are outside the currently verified
scope.

### PostgreSQL-specific integration coverage

The PostgreSQL tests also verify:

- Schema-qualified queries and writes using a non-default schema.
- Reserved table names and quoted mixed-case table and column identifiers.
- SQLAlchemy reflection of existing destination tables.
- Per-nonempty-batch transaction behavior, including rollback of a failed
  batch while preserving a previously committed batch.
- Connection return to the SQLAlchemy pool after streaming early termination,
  source result-processing failure, and successful or failed sink writes.

Shared SQL source and sink contract tests run against both SQLite and
PostgreSQL. The dedicated PostgreSQL CI matrix runs those PostgreSQL variants
alongside the PostgreSQL-specific integration tests.

## Query values and identifiers

SQL parameters are for **values**, not identifiers. Use `:parameter_name` markers and the `parameters` mapping with `SqlSource`:

```python
SqlSource(
    engine,
    "SELECT id FROM orders WHERE customer_id = :customer_id",
    parameters={"customer_id": 42},
)
```

Do not interpolate untrusted values into SQL text. If a query needs a dynamic table name, column name, or sort order, bind parameters cannot provide it. Prefer fixed query text; otherwise construct the identifier from a trusted allowlist and use the appropriate database/dialect-aware SQLAlchemy API. `SqlSource` applies the structural read-only policy described above; SQLGlot
is not the authoritative database syntax validator, a SQL sanitizer, an
injection detector, or a complete sandbox. Database authorization and the
behavior of called functions remain the application's responsibility.

`SqlSink` receives its destination table and optional schema separately and delegates table reflection/insert statement construction to SQLAlchemy. Do not treat this as validation of an arbitrary source query or as permission to pass uncontrolled identifiers into SQL text.

## Empty-data behavior

| Input condition | `SqlSource` | `SqlSink` |
| --- | --- | --- |
| Query returns no rows | Returns no batches | Not applicable |
| Source yields no batches | The pipeline does not invoke the sink | An empty iterable performs no inserts |
| Batch has zero rows but a schema | Query results do not generate this shape for an empty query | Skips the zero-row batch without inserting rows |
| Non-empty query result | Returns one batch when batching is disabled; returns one or more batches when `batch_size` is enabled | Not applicable |
| Non-empty input batch | Not applicable | Inserts the batch rows if validation succeeds |

An empty iterable and a zero-row batch are distinct in the core pipeline. SQL source queries with no rows produce the former; a sink may also receive an explicitly constructed zero-row batch from another source. When batching is disabled, a non-empty query result produces one batch. When batching is enabled, it produces as many batches as needed, each no larger than `batch_size`.

## Append and transaction boundaries

`SqlSink` opens a separate transaction for every non-empty batch. Each batch is atomic within its own transaction, subject to the database and driver. A successful batch is committed before the next batch's transaction is started.

Consequently, if a pipeline writes several batches and a later batch fails, earlier successfully committed batches remain in the destination. ETLRelay does not provide one transaction across an entire pipeline or a whole iterable of batches. A retry performed by an application may append rows again unless the application has separately designed an idempotency strategy; ETLRelay does not retry automatically.

A SQL sink batch is considered successfully committed only after
SQLAlchemy's transaction context exits successfully. Execution and commit
errors propagate to the caller; a failed batch is rolled back by its
transaction context, while previously committed batches remain committed.

Zero-row batches are skipped before table reflection, column validation,
or transaction creation. A direct `SqlSink` call therefore does not validate
the destination table for an empty batch. Through `Pipeline`, zero-row batches
still participate in the pipeline's separate output-schema compatibility checks.

## Limitations and out-of-scope behavior

- **No replace mode:** writes append rows only. There is no `replace` argument or table truncation behavior.
- **No table creation or schema migration:** the destination table must pre-exist with a compatible schema.
- **No ORM integration:** SQLAlchemy ORM models and sessions are not part of these component contracts.
- **No automatic retries:** connection, query, constraint, and write failures propagate to the caller.
- **No pipeline-wide transaction:** transactions are scoped to individual non-empty sink batches.
- **No universal memory bound:** the default source mode materializes the complete result in one batch. Batching bounds each ETLRelay batch, but driver buffering and database-side query execution can still consume additional memory. It is not keyset pagination or a guarantee of constant total memory.
- **Limited dialect coverage:** SQLite and PostgreSQL have automated integration coverage as described above. Other configured SQLAlchemy dialects need independent verification.
- **No automatic credential management or authorization layer:** the caller is responsible for configuring connections, managing secrets, and limiting database permissions.

These limits are deliberate. Additional write modes, ORM support, migrations, retries, pagination, and broader database integration should be introduced only with explicit requirements and corresponding tests.

## SQL components in YAML configuration

ETLRelay supports SQL sources and sinks through schema-version-1 YAML
configuration and through direct Python construction.

In YAML, SQL components use environment-variable references rather than
literal connection URLs. `PipelineBuilder` resolves the configured
component registrations and preflights required connection-variable
references before invoking component factories.

YAML schema version 1 remains compatible. The SQL source accepts the optional
`batch_size` and `schema` properties; the SQL sink remains append-only. The
builder preflights environment-variable references before invoking component
factories.

Unlike the direct Python API, the configuration builder does not receive an `Engine` argument. It receives the name of an environment variable containing the SQLAlchemy connection URL. `PipelineBuilder` first resolves all component registrations and calls the shared `SqlEngineFactory.preflight()` for the referenced variable names. If a variable is missing or empty, building fails before SQL component factories, engine creation, or configured source/sink I/O.

After preflight succeeds, the SQL factory creates engines on demand and caches them by environment-variable name. A single `SqlEngineFactory` is shared by the catalog's SQL source and sink factories. The caller must call `PipelineBuilder.close()` after the configured pipeline completes to dispose of these factory-owned engines and clear the resolved URLs.

This is separate from direct Python usage: a caller that constructs `SqlSource(engine, ...)` or `SqlSink(engine, ...)` continues to own and dispose of that supplied engine. The configuration lifecycle does not change the direct API contract.

See [YAML Configuration](../configuration.md) for the complete source `batch_size` and schema representation, environment-variable setup, optional driver installation, redaction behavior, supported combinations, and runnable examples.

## Class diagram: direct SQL API and configuration-managed engines

The diagram below summarizes the principal types and dependencies described on this page. Existing flow, sequence, and data-flow diagrams remain part of this document.

```mermaid
classDiagram
    direction TB

    class Source {
        <<protocol>>
        +read() Iterable~Batch~
    }
    class Sink {
        <<protocol>>
        +write(batches) None
    }
    class SqlSource {
        -engine: Engine
        -query: str
        -parameters
        +read() Iterable~Batch~
    }
    class SqlSink {
        -engine: Engine
        -table_name: str
        -schema: str
        +write(batches) None
    }
    class Engine {
        <<SQLAlchemy>>
    }
    class SqlEngineProvider {
        <<protocol>>
        +create(variable_name) Engine
    }
    class SqlEngineFactory {
        -resolved_urls
        -engines
        +preflight(references) None
        +create(variable_name) Engine
        +close() None
    }
    class SqlSourceConfigFactory {
        +build(config) SqlSource
    }
    class SqlSinkConfigFactory {
        +build(config) SqlSink
    }
    class PipelineBuilder {
        +build(config) Pipeline
        +close() None
    }

    Source <|.. SqlSource
    Sink <|.. SqlSink
    SqlSource --> Engine : borrows direct API engine
    SqlSink --> Engine : borrows direct API engine
    SqlEngineProvider <|.. SqlEngineFactory
    SqlSourceConfigFactory --> SqlEngineProvider : obtains engine
    SqlSinkConfigFactory --> SqlEngineProvider : obtains engine
    PipelineBuilder --> SqlEngineFactory : preflight and lifecycle
```
