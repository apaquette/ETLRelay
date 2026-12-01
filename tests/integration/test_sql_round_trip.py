"""Integration tests for SQL source and sink round trips."""

import os
from collections.abc import Iterator
from pathlib import Path
from uuid import uuid4

import pyarrow as pa
import pytest
from sqlalchemy import (
    Column,
    Float,
    Integer,
    MetaData,
    String,
    Table,
    bindparam,
    column,
    create_engine,
    event,
    select,
    table,
    text,
)
from sqlalchemy.engine import Engine

from etlrelay.core import Batch
from etlrelay.sinks import SqlSink
from etlrelay.sources import SqlSource


def _create_transaction_records(engine: Engine) -> None:
    """Create and seed the common customer table in an isolated database/schema."""
    metadata = MetaData()
    Table(
        "transactions",
        metadata,
        Column("id", Integer, primary_key=True),
        Column("description", String, nullable=False),
        Column("amount", Float, nullable=True),
    )

    metadata.create_all(engine)


@pytest.fixture
def sqlite_engine(tmp_path: Path) -> Iterator[Engine]:
    """Create a temporary SQLite database with a target table."""
    engine = create_engine(f"sqlite:///{tmp_path / 'sql_round_trip.db'}")

    try:
        _create_transaction_records(engine)
        yield engine
    finally:
        engine.dispose()


@pytest.fixture
def postgresql_engine() -> Iterator[Engine]:
    """Create a temporary PostgreSQL database with a target table."""
    postgres_url = os.environ.get("ETLRELAY_TEST_POSTGRES_URL")
    if not postgres_url:
        pytest.skip("ETLRELAY_TEST_POSTGRES_URL is not set")

    admin_engine = create_engine(postgres_url)
    schema = f"etlrelay_test_{uuid4().hex}"
    schema_created = False

    try:
        with admin_engine.begin() as connection:
            connection.execute(text(f'CREATE SCHEMA "{schema}"'))
        schema_created = True

        engine = create_engine(
            postgres_url,
            connect_args={"options": f"-c search_path={schema}"},
        )
        try:
            _create_transaction_records(engine)
            yield engine
        finally:
            engine.dispose()
    finally:
        try:
            if schema_created:
                with admin_engine.begin() as connection:
                    connection.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))
        finally:
            admin_engine.dispose()


@pytest.fixture(params=("sqlite_engine", "postgresql_engine"), ids=("sqlite", "postgresql"))
def sql_engine(request: pytest.FixtureRequest) -> Engine:
    """Run shared SQL sink tests against each configured database engine."""
    return request.getfixturevalue(request.param)


class TestSqlRoundTrip:
    def test_sql_sink_output_can_be_read_by_sql_source(
        self,
        sql_engine: Engine,
    ) -> None:
        """Preserve values and nulls across a SQL sink/source round trip."""
        table = pa.table(
            {
                "id": pa.array([1, 2, 3], type=pa.int64()),
                "description": pa.array(
                    ["Payment", "Refund", "Transfer"],
                    type=pa.string(),
                ),
                "amount": pa.array(
                    [12.5, None, 30.0],
                    type=pa.float64(),
                ),
            }
        )

        sink = SqlSink(sql_engine, "transactions")
        sink.write([Batch(table=table)])

        source = SqlSource(
            sql_engine,
            """
            SELECT id, description, amount
            FROM transactions
            ORDER BY id
            """,
        )
        batches = list(source.read())

        assert len(batches) == 1

        result = batches[0].table

        assert result.column_names == table.column_names
        assert result.to_pylist() == table.to_pylist()
        assert result.schema.equals(table.schema, check_metadata=False)

    @pytest.mark.parametrize(
        "batch_size",
        [None, 1],
        ids=["eager", "streaming"],
    )
    def test_sqlalchemy_select_can_read_from_database(
        self,
        sql_engine: Engine,
        batch_size: int | None,
    ) -> None:
        """Execute a SQLAlchemy Select expression against a real database."""
        input_table = pa.table(
            {
                "id": pa.array([1, 2, 3], type=pa.int64()),
                "description": pa.array(
                    ["Payment", "Refund", "Transfer"],
                    type=pa.string(),
                ),
                "amount": pa.array(
                    [12.5, None, 30.0],
                    type=pa.float64(),
                ),
            }
        )

        SqlSink(sql_engine, "transactions").write([Batch(input_table)])

        transactions = table(
            "transactions",
            column("id"),
            column("description"),
            column("amount"),
        )

        query = (
            select(
                transactions.c.id,
                transactions.c.description,
                transactions.c.amount,
            )
            .where(transactions.c.id > bindparam("minimum_id"))
            .order_by(transactions.c.id)
        )

        source = SqlSource(
            sql_engine,
            query,
            parameters={"minimum_id": 1},
            batch_size=batch_size,
            schema=pa.schema(
                [
                    pa.field("id", pa.int64()),
                    pa.field("description", pa.string()),
                    pa.field("amount", pa.float64()),
                ]
            ),
        )

        batches = list(source.read())

        expected_rows = [
            {"id": 2, "description": "Refund", "amount": None},
            {"id": 3, "description": "Transfer", "amount": 30.0},
        ]

        assert [row for batch in batches for row in batch.table.to_pylist()] == expected_rows

        expected_batch_count = 1 if batch_size is None else 2
        assert len(batches) == expected_batch_count

        assert all(isinstance(batch, Batch) for batch in batches)
        assert all(batch.table.column_names == ["id", "description", "amount"] for batch in batches)

SQL_INJECTION_PAYLOADS = [
    "' OR '1'='1",
    "' OR 1=1 --",
    "admin' --",
    "' UNION SELECT 999, 'injected', 0 --",
    "'; DROP TABLE transactions; --",
    "x' AND 1=CAST('x' AS INTEGER) --",
]


def _seed_sql_injection_records(engine: Engine) -> None:
    """Insert ordinary rows used to detect query broadening or destructive effects."""
    with engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO transactions (id, description, amount) "
                "VALUES (:id, :description, :amount)"
            ),
            [
                {"id": 1, "description": "Payment", "amount": 12.5},
                {"id": 2, "description": "Refund", "amount": 30.0},
            ],
        )


def _assert_sql_injection_records_intact(engine: Engine) -> None:
    """Verify injection-shaped values neither modified nor removed table records."""
    with engine.connect() as connection:
        rows = connection.execute(
            text("SELECT id, description FROM transactions ORDER BY id")
        ).all()

    assert rows == [(1, "Payment"), (2, "Refund")]


class TestSqlInjectionRegression:
    """Verify SQL values remain data across supported SQL source query forms."""

    @pytest.mark.parametrize("payload", SQL_INJECTION_PAYLOADS)
    def test_sql_text_bound_value_cannot_change_query_structure(
        self,
        sql_engine: Engine,
        payload: str,
    ) -> None:
        """Injection-shaped values cannot broaden a raw SQL equality predicate."""
        _seed_sql_injection_records(sql_engine)

        captured_statements: list[tuple[str, object]] = []

        def capture_bound_parameters(
            _connection: object,
            _cursor: object,
            statement: str,
            parameters: object,
            _context: object,
            _executemany: bool,
        ) -> None:
            if statement.lstrip().upper().startswith("SELECT"):
                captured_statements.append((statement, parameters))

        event.listen(sql_engine, "before_cursor_execute", capture_bound_parameters)
        try:
            source = SqlSource(
                sql_engine,
                "SELECT id FROM transactions WHERE description = :description",
                parameters={"description": payload},
            )

            assert list(source.read()) == []
        finally:
            event.remove(sql_engine, "before_cursor_execute", capture_bound_parameters)

        assert len(captured_statements) == 1
        statement, bound_parameters = captured_statements[0]
        assert payload not in statement
        assert payload in str(bound_parameters)
        _assert_sql_injection_records_intact(sql_engine)

    @pytest.mark.parametrize("payload", SQL_INJECTION_PAYLOADS)
    def test_sqlalchemy_select_bound_value_cannot_change_query_structure(
        self,
        sql_engine: Engine,
        payload: str,
    ) -> None:
        """Injection-shaped values remain bound in SQLAlchemy Core expressions."""
        _seed_sql_injection_records(sql_engine)
        transactions = table(
            "transactions",
            column("id"),
            column("description"),
        )
        query = select(transactions.c.id).where(
            transactions.c.description == bindparam("description")
        )

        source = SqlSource(
            sql_engine,
            query,
            parameters={"description": payload},
        )

        assert list(source.read()) == []
        _assert_sql_injection_records_intact(sql_engine)

    @pytest.mark.parametrize("payload", SQL_INJECTION_PAYLOADS)
    def test_textual_select_fragment_keeps_injection_shaped_value_bound(
        self,
        sql_engine: Engine,
        payload: str,
    ) -> None:
        """Text fragments in a Select expression still use separate bind values."""
        _seed_sql_injection_records(sql_engine)
        transactions = table("transactions", column("id"))
        query = select(transactions.c.id).where(
            text("description = :description")
        )

        source = SqlSource(
            sql_engine,
            query,
            parameters={"description": payload},
        )

        assert list(source.read()) == []
        _assert_sql_injection_records_intact(sql_engine)

    @pytest.mark.parametrize(
        "payload",
        [
            "' OR 1=1 --",
            "'; DROP TABLE transactions; --",
        ],
        ids=["tautology", "stacked-statement"],
    )
    def test_multiple_bound_parameters_do_not_allow_predicate_injection(
        self,
        sql_engine: Engine,
        payload: str,
    ) -> None:
        """A hostile value cannot rewrite predicates or append a second statement."""
        _seed_sql_injection_records(sql_engine)

        source = SqlSource(
            sql_engine,
            (
                "SELECT id FROM transactions "
                "WHERE description = :description OR amount = :amount"
            ),
            parameters={"description": payload, "amount": -9999.0},
        )

        assert list(source.read()) == []
        _assert_sql_injection_records_intact(sql_engine)

