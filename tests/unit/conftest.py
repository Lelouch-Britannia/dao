"""Shared pytest fixtures for unit tests."""

from unittest.mock import MagicMock

import pytest

from daolib.drivers.sql.config import DbConnectionEntry
from daolib.drivers.sql.database_config import DatabaseConfig


@pytest.fixture()
def pg_entry() -> DbConnectionEntry:
    """Valid PostgreSQL DbConnectionEntry."""
    return DbConnectionEntry(
        system="postgresql",
        username="app_user",
        password="secret",
        host="localhost",
        database="mydb",
        port=5432,
    )


@pytest.fixture()
def mysql_entry() -> DbConnectionEntry:
    """Valid MySQL DbConnectionEntry."""
    return DbConnectionEntry(
        system="mysql",
        username="app_user",
        password="secret",
        host="localhost",
        database="mydb",
        port=3306,
    )


@pytest.fixture()
def sqlite_entry() -> DbConnectionEntry:
    """Valid SQLite DbConnectionEntry."""
    return DbConnectionEntry(
        system="sqlite",
        username="",
        password="",
        host="",
        database="",
        port=0,
        pool_size=1,
        path="/tmp/test.db",
    )


@pytest.fixture()
def mssql_entry() -> DbConnectionEntry:
    """Valid SQL Server DbConnectionEntry."""
    return DbConnectionEntry(
        system="mssql",
        username="app_user",
        password="secret",
        host="sql-server.local",
        database="mydb",
        port=1433,
    )


@pytest.fixture()
def mock_engine() -> MagicMock:
    """MagicMock mimicking a SQLAlchemy Engine with pool + dialect."""
    engine = MagicMock()
    engine.dialect.name = "postgresql"

    # Mock pool API (QueuePool style)
    engine.pool.size.return_value = 10
    engine.pool.checkedout.return_value = 2
    engine.pool.checkedin.return_value = 8
    engine.pool.overflow.return_value = 0

    # Mock connect() as context manager
    mock_conn = MagicMock()
    mock_conn.__enter__ = MagicMock(return_value=mock_conn)
    mock_conn.__exit__ = MagicMock(return_value=False)
    engine.connect.return_value = mock_conn

    return engine


def make_db_config(
    entry: DbConnectionEntry,
    label: str = "prod-primary",
    *,
    critical: bool = True,
) -> DatabaseConfig:
    """Helper to build a DatabaseConfig from an entry."""
    return DatabaseConfig(label=label, config=entry, critical=critical)
