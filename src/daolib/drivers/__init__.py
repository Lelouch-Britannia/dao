"""Database drivers for SQL and NoSQL connection management."""

from daolib.drivers.base_config_loader import AbstractConfigLoader
from daolib.drivers.nosql.config import AbstractDBDriver, NoSQLConnectionEntry
from daolib.drivers.nosql.config_loader import NoSQLConfigLoader
from daolib.drivers.nosql.connector import AbstractNoSQLConnector
from daolib.drivers.nosql.health import MongoHealthStatus
from daolib.drivers.nosql.mongo_connector import MongoConnector
from daolib.drivers.nosql.mongo_driver import MongoDriver, QueryLogger
from daolib.drivers.sql.config import DbConnectionEntry
from daolib.drivers.sql.config_loader import ConfigLoader
from daolib.drivers.sql.connection_factory import ConnectionFactory
from daolib.drivers.sql.database_config import DatabaseConfig
from daolib.drivers.sql.database_connection import (
    DatabaseConnection,
    HealthStatus,
    PoolMetrics,
)
from daolib.drivers.sql.driver import SQLDriver


__all__ = [
    "AbstractConfigLoader",
    "AbstractDBDriver",
    "AbstractNoSQLConnector",
    "ConfigLoader",
    "ConnectionFactory",
    "DatabaseConfig",
    "DatabaseConnection",
    "DbConnectionEntry",
    "HealthStatus",
    "MongoConnector",
    "MongoDriver",
    "MongoHealthStatus",
    "NoSQLConfigLoader",
    "NoSQLConnectionEntry",
    "PoolMetrics",
    "QueryLogger",
    "SQLDriver",
]
