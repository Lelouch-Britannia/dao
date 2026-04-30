"""Unit tests for DatabaseConnection.

SQLDriver is mocked at its import site so no real DB connections are made.
"""

from unittest.mock import MagicMock, patch

import pytest
from sqlalchemy.exc import OperationalError

from daolib.drivers.sql.database_connection import DatabaseConnection
from daolib.exceptions import SqlDaoException


_PATCH = "daolib.drivers.sql.database_connection.SQLDriver"


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _make_db_conn(entry, label="test-primary", *, critical=True):
    return DatabaseConnection(label=label, config=entry, critical=critical)


def _mock_driver(engine):
    """Return a mock SQLDriver class whose instance.connect() returns engine."""
    mock_cls = MagicMock()
    mock_cls.return_value.connect.return_value = engine
    return mock_cls


# ---------------------------------------------------------------------------
# Lazy initialization
# ---------------------------------------------------------------------------


class TestLazyInit:
    def test_not_initialized_on_construction(self, pg_entry):
        db_conn = _make_db_conn(pg_entry)
        assert db_conn._initialized is False
        assert db_conn._engine is None

    def test_get_connection_triggers_initialize(self, pg_entry, mock_engine):
        with patch(_PATCH, _mock_driver(mock_engine)):
            db_conn = _make_db_conn(pg_entry)
            db_conn.get_connection()
        assert db_conn._initialized is True

    def test_initialize_called_only_once(self, pg_entry, mock_engine):
        mock_drv = _mock_driver(mock_engine)
        with patch(_PATCH, mock_drv):
            db_conn = _make_db_conn(pg_entry)
            db_conn.get_connection()
            db_conn.get_connection()
        # SQLDriver instantiated only once
        assert mock_drv.call_count == 1


# ---------------------------------------------------------------------------
# get_connection
# ---------------------------------------------------------------------------


class TestGetConnection:
    def test_returns_connection_from_engine(self, pg_entry, mock_engine):
        with patch(_PATCH, _mock_driver(mock_engine)):
            db_conn = _make_db_conn(pg_entry)
            conn = db_conn.get_connection()
        mock_engine.connect.assert_called_once()
        assert conn is mock_engine.connect.return_value

    def test_operational_error_raises_sql_dao_exception(self, pg_entry, mock_engine):
        mock_engine.connect.side_effect = OperationalError("conn refused", None, None)
        with patch(_PATCH, _mock_driver(mock_engine)):
            db_conn = _make_db_conn(pg_entry)
            with pytest.raises(SqlDaoException):
                db_conn.get_connection()


# ---------------------------------------------------------------------------
# check_health
# ---------------------------------------------------------------------------


class TestCheckHealth:
    def test_healthy_status_returned(self, pg_entry, mock_engine):
        # make connect() a working context manager
        mock_conn = MagicMock()
        mock_conn.__enter__ = MagicMock(return_value=mock_conn)
        mock_conn.__exit__ = MagicMock(return_value=False)
        mock_engine.connect.return_value = mock_conn

        with patch(_PATCH, _mock_driver(mock_engine)):
            db_conn = _make_db_conn(pg_entry)
            status = db_conn.check_health()

        assert status.status == "healthy"
        assert status.latency_ms is not None
        assert status.latency_ms >= 0
        assert status.error is None

    def test_init_failure_returns_unhealthy(self, pg_entry):
        broken_drv = MagicMock()
        broken_drv.return_value.connect.side_effect = Exception("cannot connect")

        with patch(_PATCH, broken_drv):
            db_conn = _make_db_conn(pg_entry)
            status = db_conn.check_health()

        assert status.status == "unhealthy"
        assert status.error is not None
        assert status.latency_ms is None

    def test_connection_failure_after_init_returns_unhealthy(
        self, pg_entry, mock_engine
    ):
        with patch(_PATCH, _mock_driver(mock_engine)):
            db_conn = _make_db_conn(pg_entry)
            # Force initialization
            db_conn.get_connection()

        # Now break connection
        mock_engine.connect.side_effect = OperationalError("timeout", None, None)
        status = db_conn.check_health()
        assert status.status == "unhealthy"

    def test_critical_flag_propagated_in_status(self, pg_entry, mock_engine):
        broken_drv = MagicMock()
        broken_drv.return_value.connect.side_effect = Exception("fail")

        with patch(_PATCH, broken_drv):
            db_conn = _make_db_conn(pg_entry, critical=False)
            status = db_conn.check_health()

        assert status.critical is False


# ---------------------------------------------------------------------------
# get_pool_metrics
# ---------------------------------------------------------------------------


class TestGetPoolMetrics:
    def test_before_init_all_zeros(self, pg_entry):
        db_conn = _make_db_conn(pg_entry)
        metrics = db_conn.get_pool_metrics()
        assert metrics.pool_size == 0
        assert metrics.checked_out == 0
        assert metrics.checked_in == 0
        assert metrics.overflow == 0
        assert metrics.total == 0

    def test_before_init_label_populated(self, pg_entry):
        db_conn = _make_db_conn(pg_entry, label="prod-primary")
        metrics = db_conn.get_pool_metrics()
        assert metrics.label == "prod-primary"
        assert metrics.host_label == "localhost:5432"

    def test_after_init_reads_pool_api(self, pg_entry, mock_engine):
        with patch(_PATCH, _mock_driver(mock_engine)):
            db_conn = _make_db_conn(pg_entry)
            db_conn.get_connection()  # trigger init

        metrics = db_conn.get_pool_metrics()
        assert metrics.pool_size == 10
        assert metrics.checked_out == 2
        assert metrics.checked_in == 8
        assert metrics.overflow == 0
        assert metrics.total == 10


# ---------------------------------------------------------------------------
# dispose
# ---------------------------------------------------------------------------


class TestDispose:
    def test_dispose_calls_engine_dispose(self, pg_entry, mock_engine):
        with patch(_PATCH, _mock_driver(mock_engine)):
            db_conn = _make_db_conn(pg_entry)
            db_conn.get_connection()

        db_conn.dispose()
        mock_engine.dispose.assert_called_once()

    def test_dispose_resets_state(self, pg_entry, mock_engine):
        with patch(_PATCH, _mock_driver(mock_engine)):
            db_conn = _make_db_conn(pg_entry)
            db_conn.get_connection()

        db_conn.dispose()
        assert db_conn._initialized is False
        assert db_conn._engine is None

    def test_dispose_idempotent_before_init(self, pg_entry):
        db_conn = _make_db_conn(pg_entry)
        db_conn.dispose()  # should not raise
        assert db_conn._engine is None


# ---------------------------------------------------------------------------
# Properties
# ---------------------------------------------------------------------------


class TestProperties:
    def test_label_property(self, pg_entry):
        db_conn = _make_db_conn(pg_entry, label="prod-primary")
        assert db_conn.label == "prod-primary"

    def test_critical_property(self, pg_entry):
        db_conn = _make_db_conn(pg_entry, critical=False)
        assert db_conn.critical is False

    def test_dialect_empty_before_init(self, pg_entry):
        db_conn = _make_db_conn(pg_entry)
        assert db_conn.dialect == ""

    def test_dialect_after_init(self, pg_entry, mock_engine):
        mock_engine.dialect.name = "postgresql"
        with patch(_PATCH, _mock_driver(mock_engine)):
            db_conn = _make_db_conn(pg_entry)
            db_conn.get_connection()
        assert db_conn.dialect == "postgresql"

    def test_supports_transactions_true_for_postgresql(self, pg_entry, mock_engine):
        mock_engine.dialect.name = "postgresql"
        with patch(_PATCH, _mock_driver(mock_engine)):
            db_conn = _make_db_conn(pg_entry)
            db_conn.get_connection()
        assert db_conn.supports_transactions is True

    def test_supports_transactions_false_for_sqlite(self, sqlite_entry, mock_engine):
        mock_engine.dialect.name = "sqlite"
        with patch(_PATCH, _mock_driver(mock_engine)):
            db_conn = _make_db_conn(sqlite_entry)
            db_conn.get_connection()
        assert db_conn.supports_transactions is False

    def test_supports_transactions_default_true_before_init(self, pg_entry):
        db_conn = _make_db_conn(pg_entry)
        assert db_conn.supports_transactions is True
