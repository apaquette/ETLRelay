"""Run a SQL-to-SQL PostgreSQL pipeline with opt-in source batching.

Install ETLRelay with PostgreSQL support:
    python -m pip install 'etlrelay[postgres]'

Set ETLRELAY_SOURCE_DATABASE_URL and ETLRELAY_SINK_DATABASE_URL to
postgresql+psycopg URLs. Both destination and source tables must already exist.
Run this from a checkout containing the examples directory:
    python examples/postgresql_pipeline.py
"""

from __future__ import annotations

import os

from sqlalchemy import create_engine

from etlrelay.pipeline import Pipeline
from etlrelay.processors import RenameColumns, SelectColumns
from etlrelay.sinks import SqlSink
from etlrelay.sources import SqlSource


def main() -> None:
    """Read PostgreSQL rows in batches and append selected columns."""
    source_url = os.environ["ETLRELAY_SOURCE_DATABASE_URL"]
    sink_url = os.environ["ETLRELAY_SINK_DATABASE_URL"]

    source_engine = create_engine(source_url)
    sink_engine = create_engine(sink_url)

    try:
        pipeline = Pipeline(
            source=SqlSource(
                source_engine,
                """
                SELECT id, amount, state
                FROM etlrelay_source_records
                WHERE state = :state
                ORDER BY id
                """,
                parameters={"state": "ready"},
                batch_size=500,
            ),
            processors=[
                SelectColumns(columns=["id", "amount"]),
                RenameColumns(mapping={"id": "record_id"}),
            ],
            sink=SqlSink(sink_engine, "etlrelay_target_records"),
        )
        pipeline.run()
    finally:
        # SQL components borrow their engines; this application owns them.
        source_engine.dispose()
        sink_engine.dispose()


if __name__ == "__main__":
    main()
