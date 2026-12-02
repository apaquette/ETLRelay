"""Unit tests for database-level read-only SQL execution."""

from types import GeneratorType
from unittest.mock import MagicMock

import pytest
from sqlalchemy import (
    Column,
    Integer,
    MetaData,
    String,
    Table,
    bindparam,
    create_engine,
    event,
    select,
    text,
)
from sqlalchemy.dialects import postgresql
from sqlalchemy.engine import CursorResult, Engine
from sqlalchemy.exc import OperationalError
from sqlalchemy.pool import QueuePool

from etlrelay.sources import SqlSource


def _sqlite_engine() -> Engine:
    """Create a single-connection in-memory pool to test connection state reuse."""
    return create_engine(
        "sqlite://",
        poolclass=QueuePool,
        pool_size=1,
        max_overflow=0,
    )


def _sqlite_query_only(engine: Engine) -> int:
    """Read SQLite's query_only setting from a borrowed pooled connection."""
    with engine.connect() as connection:
        return int(connection.exec_driver_sql("PRAGMA query_only").scalar_one())


def _allow_query_for_execution_test(monkeypatch: pytest.MonkeyPatch) -> None:
    """Bypass AST checks so these tests isolate database-level enforcement."""
    monkeypatch.setattr(
        SqlSource,
        "validate_query",
        staticmethod(lambda _query, _dialect: []),
    )


def test_sqlalchemy_select_executes_with_bound_parameters() -> None:
    """Execute a structured Select while keeping its values separately bound."""
    engine = create_engine("sqlite:///:memory:")
    metadata = MetaData()
    customers = Table(
        "customers",
        metadata,
        Column("id", Integer, primary_key=True),
        Column("name", String, nullable=False),
    )

    try:
        metadata.create_all(engine)
        with engine.begin() as connection:
            connection.execute(
                customers.insert(),
                [{"id": 1, "name": "Ada"}, {"id": 2, "name": "Grace"}],
            )

        query = (
            select(customers.c.id, customers.c.name)
            .where(customers.c.id >= bindparam("minimum_id"))
            .order_by(customers.c.id)
        )
        batches = list(SqlSource(engine, query, parameters={"minimum_id": 2}).read())

        assert len(batches) == 1
        assert batches[0].table.to_pylist() == [{"id": 2, "name": "Grace"}]
    finally:
        engine.dispose()


def test_dynamic_table_selection_uses_only_allowlisted_sqlalchemy_tables() -> None:
    """Build structured queries from approved table objects, not interpolated names."""
    engine = create_engine("sqlite:///:memory:")
    metadata = MetaData()
    customers = Table(
        "customers",
        metadata,
        Column("id", Integer, primary_key=True),
    )
    orders = Table(
        "orders",
        metadata,
        Column("id", Integer, primary_key=True),
    )
    approved_tables = {"customers": customers, "orders": orders}

    try:
        metadata.create_all(engine)
        with engine.begin() as connection:
            connection.execute(customers.insert(), [{"id": 1}, {"id": 2}])
            connection.execute(orders.insert(), [{"id": 10}])

        requested_table = "customers"
        selected_table = approved_tables[requested_table]
        batches = list(SqlSource(engine, select(selected_table.c.id)).read())

        assert len(batches) == 1
        assert batches[0].table.to_pylist() == [{"id": 1}, {"id": 2}]

        with pytest.raises(KeyError):
            approved_tables["audit_log"]
    finally:
        engine.dispose()


def test_sqlite_enables_query_only_before_running_select_and_resets_it() -> None:
    """Observe query_only while SQL executes and verify it is reset on pool return."""
    engine = _sqlite_engine()
    observed_states: list[int] = []

    @event.listens_for(engine, "before_cursor_execute")
    def observe_query_only(
        _connection,
        cursor,
        statement,
        _parameters,
        _context,
        _executemany,
    ) -> None:
        if statement.lstrip().upper().startswith("SELECT"):
            cursor.execute("PRAGMA query_only")
            observed_states.append(int(cursor.fetchone()[0]))

    try:
        batches = list(SqlSource(engine, "SELECT 1 AS value").read())

        assert len(batches) == 1
        assert batches[0].table.to_pylist() == [{"value": 1}]
        assert observed_states == [1]
        assert _sqlite_query_only(engine) == 0
    finally:
        event.remove(engine, "before_cursor_execute", observe_query_only)
        engine.dispose()


@pytest.mark.parametrize(
    ("query", "expected_rows"),
    [
        (
            "INSERT INTO records (id, name) VALUES (2, 'Grace')",
            [(1, "Ada")],
        ),
        (
            "UPDATE records SET name = 'Changed' WHERE id = 1",
            [(1, "Ada")],
        ),
        (
            "DELETE FROM records WHERE id = 1",
            [(1, "Ada")],
        ),
    ],
    ids=["insert", "update", "delete"],
)
def test_sqlite_rejects_writes_and_returns_clean_connection_to_pool(
    monkeypatch: pytest.MonkeyPatch,
    query: str,
    expected_rows: list[tuple[int, str]],
) -> None:
    """Verify SQLite rejects writes and the pooled connection becomes writable again."""
    engine = _sqlite_engine()

    try:
        with engine.begin() as connection:
            connection.exec_driver_sql(
                "CREATE TABLE records (id INTEGER PRIMARY KEY, name TEXT NOT NULL)"
            )
            connection.exec_driver_sql("INSERT INTO records (id, name) VALUES (1, 'Ada')")

        _allow_query_for_execution_test(monkeypatch)
        source = SqlSource(engine, query)

        with pytest.raises(OperationalError):
            list(source.read())

        assert _sqlite_query_only(engine) == 0

        # A subsequent borrower must receive a normal read-write connection.
        with engine.begin() as connection:
            connection.execute(text("INSERT INTO records (id, name) VALUES (2, 'Grace')"))
            rows = connection.execute(text("SELECT id, name FROM records ORDER BY id")).all()

        assert rows == expected_rows + [(2, "Grace")]
    finally:
        engine.dispose()


def test_sqlite_resets_query_only_after_query_execution_failure(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Restore SQLite connection state when a read-only query itself fails."""
    engine = _sqlite_engine()
    observed_states: list[int] = []

    @event.listens_for(engine, "before_cursor_execute")
    def observe_query_only(
        _connection,
        cursor,
        statement,
        _parameters,
        _context,
        _executemany,
    ) -> None:
        if statement.lstrip().upper().startswith("SELECT"):
            cursor.execute("PRAGMA query_only")
            observed_states.append(int(cursor.fetchone()[0]))

    try:
        _allow_query_for_execution_test(monkeypatch)
        source = SqlSource(engine, "SELECT id FROM missing_table")

        with pytest.raises(OperationalError):
            list(source.read())

        assert observed_states == [1]
        assert _sqlite_query_only(engine) == 0
    finally:
        event.remove(engine, "before_cursor_execute", observe_query_only)
        engine.dispose()


def test_sqlite_resets_query_only_when_result_close_raises(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Restore connection state even when closing the SQL result raises."""
    engine = _sqlite_engine()
    original_close = CursorResult.close

    def close_then_raise(result: CursorResult) -> None:
        original_close(result)
        if result.context.statement.lstrip().upper().startswith("SELECT"):
            raise RuntimeError("simulated result close failure")

    try:
        with monkeypatch.context() as patch:
            patch.setattr(CursorResult, "close", close_then_raise)

            with pytest.raises(RuntimeError, match="simulated result close failure"):
                list(SqlSource(engine, "SELECT 1 AS value").read())

        # A result-close failure must not leave query_only enabled on the pooled
        # SQLite connection.
        assert _sqlite_query_only(engine) == 0
    finally:
        engine.dispose()


def test_sqlite_discards_connection_when_query_only_cannot_be_restored(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Discard dirty connections and still close the result after reset failure."""
    engine = _sqlite_engine()
    original_close = CursorResult.close
    closed_results: list[bool] = []

    def observe_result_close(result: CursorResult) -> None:
        closed_results.append(True)
        original_close(result)

    @event.listens_for(engine, "before_cursor_execute")
    def fail_query_only_reset(
        _connection,
        _cursor,
        statement,
        _parameters,
        _context,
        _executemany,
    ) -> None:
        if statement.strip().upper() == "PRAGMA QUERY_ONLY = 0":
            raise RuntimeError("simulated query_only reset failure")

    invalidated_connections: list[bool] = []

    @event.listens_for(engine, "invalidate")
    def observe_invalidation(_dbapi_connection, _connection_record, _exception) -> None:
        invalidated_connections.append(True)

    try:
        monkeypatch.setattr(CursorResult, "close", observe_result_close)

        with pytest.raises(RuntimeError, match="simulated query_only reset failure"):
            list(SqlSource(engine, "SELECT 1 AS value").read())

        assert invalidated_connections
        assert closed_results == [True]
        assert _sqlite_query_only(engine) == 0
    finally:
        engine.dispose()


def test_sqlite_resets_query_only_when_streaming_iterator_is_closed_early() -> None:
    """Restore connection state when a streaming consumer stops before exhaustion."""
    engine = _sqlite_engine()
    observed_states: list[int] = []

    @event.listens_for(engine, "before_cursor_execute")
    def observe_query_only(
        _connection,
        cursor,
        statement,
        _parameters,
        _context,
        _executemany,
    ) -> None:
        if statement.lstrip().upper().startswith("SELECT"):
            cursor.execute("PRAGMA query_only")
            observed_states.append(int(cursor.fetchone()[0]))

    try:
        with engine.begin() as connection:
            connection.exec_driver_sql("CREATE TABLE records (id INTEGER PRIMARY KEY)")
            connection.exec_driver_sql("INSERT INTO records (id) VALUES (1), (2)")

        batches = SqlSource(
            engine,
            "SELECT id FROM records ORDER BY id",
            batch_size=1,
        ).read()

        # Streaming mode must return a generator so consumers can close it early.
        assert isinstance(batches, GeneratorType)

        first_batch = next(batches)
        assert first_batch.table.to_pylist() == [{"id": 1}]
        assert observed_states == [1]

        batches.close()

        assert _sqlite_query_only(engine) == 0
    finally:
        event.remove(engine, "before_cursor_execute", observe_query_only)
        engine.dispose()


@pytest.mark.parametrize("batch_size", [None, 2], ids=["eager", "streaming"])
def test_postgresql_source_configures_read_only_before_query_execution(
    batch_size: int | None,
) -> None:
    """Apply PostgreSQL's read-only transaction option before executing the query."""
    engine = MagicMock(spec=Engine)
    engine.dialect = postgresql.dialect()

    connection = MagicMock()
    connection.execution_options.return_value = connection
    connection_context = MagicMock()
    connection_context.__enter__.return_value = connection
    connection_context.__exit__.return_value = False
    engine.connect.return_value = connection_context

    result = MagicMock()
    result.keys.return_value = ["id"]

    if batch_size is None:
        result.mappings.return_value = [{"id": 1}]
    else:
        mapping_result = MagicMock()
        mapping_result.partitions.return_value = iter([[{"id": 1}]])
        result.mappings.return_value = mapping_result

    connection.execute.return_value = result

    batches = list(
        SqlSource(
            engine,
            "SELECT id FROM records",
            batch_size=batch_size,
        ).read()
    )

    assert len(batches) == 1
    assert batches[0].table.to_pylist() == [{"id": 1}]

    readonly_calls = [
        call
        for call in connection.execution_options.call_args_list
        if call.kwargs.get("postgresql_readonly") is True
    ]
    assert readonly_calls

    readonly_index = next(
        index
        for index, call in enumerate(connection.mock_calls)
        if call[0] == "execution_options" and call.kwargs.get("postgresql_readonly") is True
    )
    begin_index = next(
        index for index, call in enumerate(connection.mock_calls) if call[0] == "begin"
    )
    execute_index = next(
        index for index, call in enumerate(connection.mock_calls) if call[0] == "execute"
    )
    assert readonly_index < begin_index < execute_index

    if batch_size is not None:
        assert any(
            call.kwargs.get("yield_per") == batch_size
            for call in connection.execution_options.call_args_list
        )

    result.close.assert_called_once_with()
    connection_context.__exit__.assert_called_once()
    engine.dispose.assert_not_called()
