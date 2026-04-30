"""Unit tests for @InjectConnection decorator.

Tests cover:
- Constructor validation
- Manual connection passthrough (raw SQL + ORM testing escape hatch)
- Read path: READ UNCOMMITTED isolation
- Write path: transaction wrapping
- Label resolution (explicit / default / missing)
- query_timeout dialect routing (pg / mysql / mssql)
- kwargs passthrough to wrapped function
"""

from unittest.mock import MagicMock, call, patch

import pytest
from sqlalchemy.engine import Connection

from daolib.dao.sql.base_sql_dao import BaseHelperSqlDao
from daolib.dao.sql.decorator import InjectConnection


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _make_conn_ctx(dialect="postgresql"):
    """Build a mock connection context manager (mimics db_conn.get_connection())."""
    conn = MagicMock(spec=Connection)
    read_conn = MagicMock()
    conn.execution_options.return_value = read_conn

    # begin() context manager for write path
    txn = MagicMock()
    txn.__enter__ = MagicMock(return_value=txn)
    txn.__exit__ = MagicMock(return_value=False)
    conn.begin.return_value = txn

    # get_connection() context manager
    ctx = MagicMock()
    ctx.__enter__ = MagicMock(return_value=conn)
    ctx.__exit__ = MagicMock(return_value=False)
    return ctx, conn, read_conn


def _make_instance(label="prod-primary", dialect="postgresql"):
    """Build a DAO-like instance with a mock factory wired up."""
    ctx, conn, read_conn = _make_conn_ctx(dialect)

    db_conn = MagicMock()
    db_conn.get_connection.return_value = ctx
    db_conn.dialect = dialect

    factory = MagicMock()
    factory.get_database.return_value = db_conn

    instance = MagicMock()
    instance.factory = factory
    instance.default_label = label
    return instance, conn, read_conn, db_conn


# ---------------------------------------------------------------------------
# Constructor validation
# ---------------------------------------------------------------------------


class TestConstructorValidation:
    def test_query_timeout_with_write_raises(self):
        with pytest.raises(
            ValueError, match="query_timeout cannot be used with is_write=True"
        ):
            InjectConnection(is_write=True, query_timeout=30)

    def test_query_timeout_with_read_allowed(self):
        dec = InjectConnection(is_write=False, query_timeout=30)
        assert dec.query_timeout == 30

    def test_defaults(self):
        dec = InjectConnection()
        assert dec.is_write is False
        assert dec.db_label is None
        assert dec.query_timeout is None


# ---------------------------------------------------------------------------
# Manual connection passthrough — raw SQL + ORM escape hatch
# ---------------------------------------------------------------------------


class TestManualConnectionPassthrough:
    def test_raw_sql_passthrough_bypasses_factory(self):
        """When first arg is a Connection, factory is never touched."""
        received = []

        @InjectConnection(is_write=False)
        def query(self, conn, user_id):
            received.append((conn, user_id))
            return "result"

        mock_conn = MagicMock(spec=Connection)
        instance = MagicMock()
        result = query(instance, mock_conn, 42)

        assert result == "result"
        assert received == [(mock_conn, 42)]
        instance.factory.get_database.assert_not_called()

    def test_orm_style_passthrough(self):
        """ORM usage: same passthrough pattern, connection used for ORM queries."""
        orm_results = []

        @InjectConnection(is_write=True)
        def get_user(self, conn, user_id):
            # Simulates ORM: conn.execute(select(User).where(User.id == user_id))
            orm_results.append(conn.execute(f"SELECT User WHERE id={user_id}"))
            return orm_results

        mock_conn = MagicMock(spec=Connection)
        instance = MagicMock()
        get_user(instance, mock_conn, 99)

        # Factory not called, ORM execute went straight to the connection
        instance.factory.get_database.assert_not_called()
        mock_conn.execute.assert_called_once()

    def test_kwargs_passed_through_on_passthrough(self):
        received = {}

        @InjectConnection()
        def query(self, conn, **kwargs):
            received.update(kwargs)

        mock_conn = MagicMock(spec=Connection)
        query(MagicMock(), mock_conn, limit=10, offset=5)
        assert received == {"limit": 10, "offset": 5}


# ---------------------------------------------------------------------------
# Read path
# ---------------------------------------------------------------------------


class TestReadPath:
    def test_sets_read_uncommitted_isolation(self):
        instance, conn, read_conn, _ = _make_instance()

        @InjectConnection(is_write=False)
        def query(self, connection):
            return connection

        result = query(instance)
        conn.execution_options.assert_called_once_with(
            isolation_level="READ UNCOMMITTED"
        )
        assert result is read_conn

    def test_no_transaction_on_read(self):
        instance, _conn, _read_conn, _ = _make_instance()

        @InjectConnection(is_write=False)
        def query(self, connection):
            return connection

        query(instance)
        _conn.begin.assert_not_called()

    def test_uses_default_label(self):
        instance, _, _, _ = _make_instance(label="prod-primary")

        @InjectConnection(is_write=False)
        def query(self, connection):
            pass

        query(instance)
        instance.factory.get_database.assert_called_once_with("prod-primary")

    def test_explicit_label_overrides_default(self):
        instance, _, _, _ = _make_instance(label="prod-primary")

        @InjectConnection(is_write=False, db_label="dev-primary")
        def query(self, connection):
            pass

        query(instance)
        instance.factory.get_database.assert_called_once_with("dev-primary")


# ---------------------------------------------------------------------------
# Write path
# ---------------------------------------------------------------------------


class TestWritePath:
    def test_wraps_in_transaction(self):
        instance, conn, _, _ = _make_instance()

        @InjectConnection(is_write=True)
        def save(self, connection):
            return "saved"

        result = save(instance)
        conn.begin.assert_called_once()
        assert result == "saved"

    def test_no_read_uncommitted_on_write(self):
        instance, conn, _, _ = _make_instance()

        @InjectConnection(is_write=True)
        def save(self, connection):
            pass

        save(instance)
        conn.execution_options.assert_not_called()

    def test_write_receives_raw_connection_not_read_conn(self):
        instance, conn, _read_conn, _ = _make_instance()
        received = []

        @InjectConnection(is_write=True)
        def save(self, connection):
            received.append(connection)

        save(instance)
        assert received[0] is conn


# ---------------------------------------------------------------------------
# Label resolution errors
# ---------------------------------------------------------------------------


class TestLabelResolution:
    def test_no_factory_raises_attribute_error(self):
        instance = MagicMock()
        instance.factory = None

        @InjectConnection(is_write=False)
        def query(self, connection):
            pass

        with pytest.raises(AttributeError, match="factory"):
            query(instance)

    def test_no_label_anywhere_raises_attribute_error(self):
        instance = MagicMock()
        instance.factory = MagicMock()
        instance.default_label = None

        @InjectConnection(is_write=False)
        def query(self, connection):
            pass

        with pytest.raises(AttributeError, match="default_label"):
            query(instance)


# ---------------------------------------------------------------------------
# query_timeout dialect routing
# ---------------------------------------------------------------------------


class TestQueryTimeoutDialect:
    def test_postgresql_sets_statement_timeout(self):
        instance, _conn, read_conn, _ = _make_instance(dialect="postgresql")

        @InjectConnection(is_write=False, query_timeout=30)
        def query(self, connection):
            pass

        query(instance)
        read_conn.execute.assert_called_once()
        sql_text = str(read_conn.execute.call_args.args[0])
        assert "statement_timeout" in sql_text
        assert "30000" in sql_text

    def test_mysql_sets_max_execution_time(self):
        instance, _conn, read_conn, _ = _make_instance(dialect="mysql")

        @InjectConnection(is_write=False, query_timeout=10)
        def query(self, connection):
            pass

        query(instance)
        read_conn.execute.assert_called_once()
        sql_text = str(read_conn.execute.call_args.args[0])
        assert "MAX_EXECUTION_TIME" in sql_text
        assert "10000" in sql_text

    def test_mssql_no_set_statement(self):
        instance, _conn, read_conn, _ = _make_instance(dialect="mssql")

        @InjectConnection(is_write=False, query_timeout=60)
        def query(self, connection):
            pass

        query(instance)
        # MSSQL uses engine-level timeout — no SET statement should be issued
        read_conn.execute.assert_not_called()

    def test_no_timeout_no_execute(self):
        instance, _conn, read_conn, _ = _make_instance(dialect="postgresql")

        @InjectConnection(is_write=False)
        def query(self, connection):
            pass

        query(instance)
        read_conn.execute.assert_not_called()


# ---------------------------------------------------------------------------
# kwargs passthrough via factory path
# ---------------------------------------------------------------------------


class TestKwargsPassthrough:
    def test_kwargs_reach_wrapped_function(self):
        instance, _, _, _ = _make_instance()
        received = {}

        @InjectConnection(is_write=False)
        def query(self, connection, **kwargs):
            received.update(kwargs)

        query(instance, limit=5, page=2)
        assert received == {"limit": 5, "page": 2}

    def test_positional_args_reach_wrapped_function(self):
        instance, _, _, _ = _make_instance()
        received = []

        @InjectConnection(is_write=False)
        def query(self, connection, user_id, name):
            received.extend([user_id, name])

        query(instance, 42, "Alice")
        assert received == [42, "Alice"]
