# YAML Configuration Examples

These nine local YAML files exercise schema-v1 source/sink combinations using CSV, Parquet, and SQLite. A separate PostgreSQL example demonstrates a batched SQL source and append-only SQL sink:

| File | Source | Sink |
|---|---|---|
| `csv_to_csv.yaml` | CSV file | CSV file |
| `csv_to_parquet.yaml` | CSV file | Parquet file |
| `parquet_to_csv.yaml` | Parquet file | CSV file |
| `parquet_to_parquet.yaml` | Parquet file | Parquet file |
| `csv_to_sql.yaml` | CSV file | SQL table |
| `parquet_to_sql.yaml` | Parquet file | SQL table |
| `sql_to_csv.yaml` | SQL query | CSV file |
| `sql_to_parquet.yaml` | SQL query | Parquet file |
| `sql_to_sql.yaml` | SQLite SQL query | SQLite SQL table |
| `postgresql/postgresql_batched_pipeline.yaml` | PostgreSQL SQL query with batch_size 500 | PostgreSQL SQL table (requires the optional postgres extra) |

Run from the repository root. The data-preparation script recreates the sample files and both SQLite databases (including the existing target table):

```bash
python examples/configuration/prepare_demo_data.py
```

Configure the environment variables before executing SQL examples:

```bash
export ETLRELAY_SOURCE_DATABASE_URL="sqlite:///examples/configuration/data/source.db"
export ETLRELAY_SINK_DATABASE_URL="sqlite:///examples/configuration/data/sink.db"
```

Run an example with the shared runner:

```bash
python examples/configuration/run.py examples/configuration/csv_to_csv.yaml
python examples/configuration/run.py examples/configuration/sql_to_sql.yaml
```

The file source and sink paths are interpreted from the process working directory through the configured local-storage base path. The SQL configurations refer to environment-variable names; they do not contain SQLAlchemy URLs. The demo values are local SQLite URLs without credentials.

The examples deliberately use the same fields (`id`, `amount`, `state`) and processors: select `id` and `amount`, filter for non-negative amounts, and rename `id` to `record_id`. SQL sink targets have the matching columns `record_id` and `amount` and are created by the setup script, not by `SqlSink`.

## Expected results and repeat runs

Every configuration writes these records, with columns `record_id`, `amount`:

| record_id | amount |
| --- | --- |
| 1 | 18.5 |
| 2 | 27.0 |
| 3 | 0.0 |

The negative amount is filtered out. File outputs are overwritten. SQL outputs
append; running multiple SQL-sink examples without resetting the demo tables
accumulates rows. Run `prepare_demo_data.py` before each independent SQL-sink
example when comparing with this table. That script drops/recreates the named
demo tables and rewrites demo inputs; use only disposable demo resources.

You can use the installed CLI instead of the Python runner:

```bash
etlrelay validate examples/configuration/csv_to_parquet.yaml
etlrelay run examples/configuration/csv_to_parquet.yaml
```

On Windows PowerShell, configure the SQL variables with:

```powershell
$env:ETLRELAY_SOURCE_DATABASE_URL = "sqlite:///examples/configuration/data/source.db"
$env:ETLRELAY_SINK_DATABASE_URL = "sqlite:///examples/configuration/data/sink.db"
```

Use the same example commit as the installed candidate. `validate` reads and
checks configuration but does not create outputs, build runtime components, or
resolve SQL environment values. Build preflight belongs to `run`.


## PostgreSQL batching example

The PostgreSQL example is separate from the nine self-contained SQLite/file
examples. It reads from an existing PostgreSQL source table and appends to an
existing destination table. It uses Psycopg 3 through the optional package
extra and obtains URLs from environment variables:

~~~bash
python -m pip install 'etlrelay[postgres]'
export ETLRELAY_SOURCE_DATABASE_URL='postgresql+psycopg://user:password@localhost:5432/source_db'
export ETLRELAY_SINK_DATABASE_URL='postgresql+psycopg://user:password@localhost:5432/target_db'
~~~

The URLs above are placeholders. Inject real secrets through your runtime
environment or secret manager; do not commit credentials to YAML or source
control.

The example expects etlrelay_source_records in the source database and
etlrelay_target_records in the destination database. Create compatible
tables using the supplied postgresql/setup.sql script against the appropriate
database, then run:

~~~bash
etlrelay validate examples/configuration/postgresql/postgresql_batched_pipeline.yaml
etlrelay run examples/configuration/postgresql/postgresql_batched_pipeline.yaml
~~~

The source selects rows with a bound state parameter and requests batches
of at most 500 rows. The sink appends to the existing destination table.
Repeated runs append duplicate output rows; reset or isolate the destination
table when comparing repeated demonstrations. validate checks the YAML
structure and fields but does not connect to PostgreSQL; connection-variable
preflight and database execution occur during run.

This example is intended for a disposable demonstration database, not as a
database migration or production table-provisioning procedure.
