"""Unit tests for SQLDriver.

All SQLAlchemy create_engine calls are mocked — no real DB connections.
"""

from unittest.mock import MagicMock, call, patch

import pytest
from sqlalchemy.exc import OperationalError

from daolib.drivers.sql.driver import SQLDriver


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _make_mock_engine():
    """Build a mock Engine whose connect() works as a context manager."""
    engine = MagicMock()
    conn = MagicMock()
    conn.__enter__ = MagicMock(return_value=conn)
    conn.__exit__ = MagicMock(return_value=False)
    engine.connect.return_value = conn
    engine.dialect.name = "postgresql"
    return engine


# ---------------------------------------------------------------------------
# Role extraction
# ---------------------------------------------------------------------------


class TestRoleExtraction:
    def test_primary_role(self, pg_entry):
        driver = SQLDriver(config=pg_entry, label="prod-primary")
        assert driver.role == "primary"

    def test_secondary_role(self, pg_entry):
        driver = SQLDriver(config=pg_entry, label="dev-secondary")
        assert driver.role == "secondary"

    def test_no_hyphen_returns_unknown(self, pg_entry):
        driver = SQLDriver(config=pg_entry, label="nohyphen")
        assert driver.role == "unknown"

    def test_multiple_hyphens_uses_last_segment(self, pg_entry):
        driver = SQLDriver(config=pg_entry, label="prod-us-east-replica")
        assert driver.role == "replica"


# ---------------------------------------------------------------------------
# connect() — engine kwargs for SQLite vs network DB
# ---------------------------------------------------------------------------


class TestConnectKwargs:
    def test_sqlite_omits_network_pool_kwargs(self, sqlite_entry, mock_engine):
        with patch(
            "daolib.drivers.sql.driver.sqlalchemy.create_engine",
            return_value=mock_engine,
        ) as mock_create:
            driver = SQLDriver(
                config=sqlite_entry, label="test-primary", enable_query_logging=False
            )
            driver.connect()

        _, kwargs = mock_create.call_args
        assert "pool_size" in kwargs
        assert "max_overflow" not in kwargs
        assert "pool_recycle" not in kwargs
        assert "pool_timeout" not in kwargs

    def test_network_db_includes_all_pool_kwargs(self, pg_entry, mock_engine):
        with patch(
            "daolib.drivers.sql.driver.sqlalchemy.create_engine",
            return_value=mock_engine,
        ) as mock_create:
            driver = SQLDriver(
                config=pg_entry, label="test-primary", enable_query_logging=False
            )
            driver.connect()

        _, kwargs = mock_create.call_args
        for key in (
            "pool_size",
            "max_overflow",
            "pool_recycle",
            "pool_timeout",
            "pool_pre_ping",
        ):
            assert key in kwargs, f"Expected kwarg '{key}' missing"

    def test_pool_pre_ping_always_included(self, pg_entry, mock_engine):
        with patch(
            "daolib.drivers.sql.driver.sqlalchemy.create_engine",
            return_value=mock_engine,
        ) as mock_create:
            SQLDriver(
                config=pg_entry, label="t-p", enable_query_logging=False
            ).connect()

        _, kwargs = mock_create.call_args
        assert kwargs["pool_pre_ping"] is True


# ---------------------------------------------------------------------------
# connect() idempotency
# ---------------------------------------------------------------------------


class TestConnectIdempotency:
    def test_second_call_returns_same_engine(self, pg_entry, mock_engine):
        with patch(
            "daolib.drivers.sql.driver.sqlalchemy.create_engine",
            return_value=mock_engine,
        ) as mock_create:
            driver = SQLDriver(config=pg_entry, label="t-p", enable_query_logging=False)
            e1 = driver.connect()
            e2 = driver.connect()

        assert e1 is e2
        # create_engine must only be called once
        mock_create.assert_called_once()


# ---------------------------------------------------------------------------
# connect() — query logging toggle
# ---------------------------------------------------------------------------


class TestQueryLoggingToggle:
    def test_logging_disabled_skips_listener_registration(self, pg_entry, mock_engine):
        with patch(
            "daolib.drivers.sql.driver.sqlalchemy.create_engine",
            return_value=mock_engine,
        ):
            with patch("sqlalchemy.event.listen") as mock_listen:
                driver = SQLDriver(
                    config=pg_entry, label="t-p", enable_query_logging=False
                )
                driver.connect()
        mock_listen.assert_not_called()

    def test_logging_enabled_registers_listeners(self, pg_entry, mock_engine):
        with patch(
            "daolib.drivers.sql.driver.sqlalchemy.create_engine",
            return_value=mock_engine,
        ):
            with patch("sqlalchemy.event.listen") as mock_listen:
                driver = SQLDriver(
                    config=pg_entry, label="t-p", enable_query_logging=True
                )
                driver.connect()
        assert mock_listen.call_count >= 1


# ---------------------------------------------------------------------------
# connect() — OperationalError during ping
# ---------------------------------------------------------------------------


class TestConnectErrors:
    def test_operational_error_on_ping_propagates(self, pg_entry):
        broken_engine = MagicMock()
        broken_engine.connect.side_effect = OperationalError("timeout", None, None)

        with patch(
            "daolib.drivers.sql.driver.sqlalchemy.create_engine",
            return_value=broken_engine,
        ):
            driver = SQLDriver(config=pg_entry, label="t-p", enable_query_logging=False)
            with pytest.raises(OperationalError):
                driver.connect()
