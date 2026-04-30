"""Unit tests for ConnectionFactory.

DatabaseConnection is mocked so no engine or DB connection is created.
"""

from unittest.mock import MagicMock, patch

import pytest

from daolib.drivers.sql.connection_factory import ConnectionFactory
from daolib.drivers.sql.database_config import DatabaseConfig
from daolib.drivers.sql.database_connection import PoolMetrics


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _mock_db_conn(
    label: str, host_label: str = "localhost:5432", *, critical: bool = True
):
    """Build a mock DatabaseConnection with realistic pool metrics."""
    conn = MagicMock()
    conn.label = label
    conn.critical = critical
    conn.get_pool_metrics.return_value = PoolMetrics(
        host_label=host_label,
        label=label,
        pool_size=10,
        checked_out=2,
        checked_in=8,
        overflow=0,
        total=10,
    )
    return conn


def _db_config(entry, label: str, *, critical: bool = True) -> DatabaseConfig:
    return DatabaseConfig(label=label, config=entry, critical=critical)


# ---------------------------------------------------------------------------
# register_database
# ---------------------------------------------------------------------------


class TestRegisterDatabase:
    def test_register_adds_to_registry(self, pg_entry):
        factory = ConnectionFactory()
        config = _db_config(pg_entry, "prod-primary")
        with patch("daolib.drivers.sql.connection_factory.DatabaseConnection"):
            factory.register_database(config)
        assert "prod-primary" in factory._databases

    def test_duplicate_label_raises_value_error(self, pg_entry):
        factory = ConnectionFactory()
        config = _db_config(pg_entry, "prod-primary")
        with patch("daolib.drivers.sql.connection_factory.DatabaseConnection"):
            factory.register_database(config)
            with pytest.raises(ValueError, match="already registered"):
                factory.register_database(config)

    def test_multiple_different_labels_allowed(self, pg_entry, mysql_entry):
        factory = ConnectionFactory()
        with patch("daolib.drivers.sql.connection_factory.DatabaseConnection"):
            factory.register_database(_db_config(pg_entry, "prod-primary"))
            factory.register_database(_db_config(mysql_entry, "dev-primary"))
        assert len(factory._databases) == 2


# ---------------------------------------------------------------------------
# get_database
# ---------------------------------------------------------------------------


class TestGetDatabase:
    def test_returns_correct_connection(self, pg_entry):
        factory = ConnectionFactory()
        config = _db_config(pg_entry, "prod-primary")
        mock_conn = MagicMock()
        with patch(
            "daolib.drivers.sql.connection_factory.DatabaseConnection",
            return_value=mock_conn,
        ):
            factory.register_database(config)
            result = factory.get_database("prod-primary")
        assert result is mock_conn

    def test_unknown_label_raises_key_error(self):
        factory = ConnectionFactory()
        with pytest.raises(KeyError, match="not registered"):
            factory.get_database("unknown")


# ---------------------------------------------------------------------------
# unregister_database
# ---------------------------------------------------------------------------


class TestUnregisterDatabase:
    def test_unregister_removes_from_registry(self, pg_entry):
        factory = ConnectionFactory()
        mock_conn = MagicMock()
        with patch(
            "daolib.drivers.sql.connection_factory.DatabaseConnection",
            return_value=mock_conn,
        ):
            factory.register_database(_db_config(pg_entry, "prod-primary"))
        factory.unregister_database("prod-primary")
        assert "prod-primary" not in factory._databases

    def test_unregister_calls_dispose(self, pg_entry):
        factory = ConnectionFactory()
        mock_conn = MagicMock()
        with patch(
            "daolib.drivers.sql.connection_factory.DatabaseConnection",
            return_value=mock_conn,
        ):
            factory.register_database(_db_config(pg_entry, "prod-primary"))
        factory.unregister_database("prod-primary")
        mock_conn.dispose.assert_called_once()

    def test_unregister_unknown_label_raises(self):
        factory = ConnectionFactory()
        with pytest.raises(KeyError, match="not registered"):
            factory.unregister_database("ghost")


# ---------------------------------------------------------------------------
# dispose_all
# ---------------------------------------------------------------------------


class TestDisposeAll:
    def test_disposes_all_connections(self, pg_entry, mysql_entry):
        factory = ConnectionFactory()
        conn_a, conn_b = MagicMock(), MagicMock()
        side_effects = [conn_a, conn_b]
        with patch(
            "daolib.drivers.sql.connection_factory.DatabaseConnection",
            side_effect=side_effects,
        ):
            factory.register_database(_db_config(pg_entry, "prod-primary"))
            factory.register_database(_db_config(mysql_entry, "dev-primary"))

        factory.dispose_all()
        conn_a.dispose.assert_called_once()
        conn_b.dispose.assert_called_once()

    def test_clears_registry_after_dispose(self, pg_entry):
        factory = ConnectionFactory()
        with patch("daolib.drivers.sql.connection_factory.DatabaseConnection"):
            factory.register_database(_db_config(pg_entry, "prod-primary"))
        factory.dispose_all()
        assert factory._databases == {}

    def test_dispose_error_does_not_abort_others(self, pg_entry, mysql_entry):
        factory = ConnectionFactory()
        conn_a, conn_b = MagicMock(), MagicMock()
        conn_a.dispose.side_effect = RuntimeError("dispose failed")
        side_effects = [conn_a, conn_b]
        with patch(
            "daolib.drivers.sql.connection_factory.DatabaseConnection",
            side_effect=side_effects,
        ):
            factory.register_database(_db_config(pg_entry, "prod-primary"))
            factory.register_database(_db_config(mysql_entry, "dev-primary"))

        factory.dispose_all()  # should not raise
        conn_b.dispose.assert_called_once()


# ---------------------------------------------------------------------------
# get_all_metrics
# ---------------------------------------------------------------------------


class TestGetAllMetrics:
    def test_returns_metrics_for_all_labels(self, pg_entry, mysql_entry):
        factory = ConnectionFactory()
        conn_a = _mock_db_conn("prod-primary")
        conn_b = _mock_db_conn("dev-primary", host_label="mysql.local:3306")
        with patch(
            "daolib.drivers.sql.connection_factory.DatabaseConnection",
            side_effect=[conn_a, conn_b],
        ):
            factory.register_database(_db_config(pg_entry, "prod-primary"))
            factory.register_database(_db_config(mysql_entry, "dev-primary"))

        metrics = factory.get_all_metrics()
        assert "prod-primary" in metrics
        assert "dev-primary" in metrics
        assert metrics["prod-primary"].pool_size == 10

    def test_empty_factory_returns_empty_dict(self):
        factory = ConnectionFactory()
        assert factory.get_all_metrics() == {}


# ---------------------------------------------------------------------------
# get_host_pool_summary
# ---------------------------------------------------------------------------


class TestGetHostPoolSummary:
    def test_aggregates_labels_for_same_host(self, pg_entry):
        factory = ConnectionFactory()
        conn_a = _mock_db_conn("prod-primary", host_label="db.prod.com:5432")
        conn_b = _mock_db_conn("prod-secondary", host_label="db.prod.com:5432")
        with patch(
            "daolib.drivers.sql.connection_factory.DatabaseConnection",
            side_effect=[conn_a, conn_b],
        ):
            factory.register_database(_db_config(pg_entry, "prod-primary"))
            factory.register_database(_db_config(pg_entry, "prod-secondary"))

        summary = factory.get_host_pool_summary("db.prod.com:5432")
        assert set(summary["labels"]) == {"prod-primary", "prod-secondary"}
        assert summary["total_pool_size"] == 20
        assert summary["total_checked_out"] == 4

    def test_unknown_host_returns_zero_dict(self):
        factory = ConnectionFactory()
        summary = factory.get_host_pool_summary("ghost:9999")
        assert summary["host"] == "ghost:9999"
        assert summary["labels"] == []
        assert summary["total_pool_size"] == 0
