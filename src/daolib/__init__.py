"""Database Access Object Library (DAO).

A comprehensive library for SQL and NoSQL database access with support for
SQLAlchemy, MongoDB (Motor/Beanie), and structured error handling.
"""

from daolib.constants import (
    Constants,
    DaoErrorCode,
    DatabaseRole,
    Environment,
    InfraErrorCode,
    LogEvent,
    LogOutcome,
)
from daolib.dao.sql.base_sql_dao import BaseHelperSqlDao
from daolib.dao.sql.decorator import InjectConnection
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
from daolib.exceptions import (
    DaoException,
    MongoConnectionException,
    MongoODMException,
    SqlDaoException,
)
from daolib.logger import LogBuilder


__version__ = "2.0.0"

__all__ = [
    "AbstractConfigLoader",
    "AbstractDBDriver",
    "AbstractNoSQLConnector",
    "BaseHelperSqlDao",
    "ConfigLoader",
    "ConnectionFactory",
    "Constants",
    "DaoErrorCode",
    "DaoException",
    "DatabaseConfig",
    "DatabaseConnection",
    "DatabaseRole",
    "DbConnectionEntry",
    "Environment",
    "HealthStatus",
    "InfraErrorCode",
    "InjectConnection",
    "LogBuilder",
    "LogEvent",
    "LogOutcome",
    "MongoConnectionException",
    "MongoConnector",
    "MongoDriver",
    "MongoHealthStatus",
    "MongoODMException",
    "NoSQLConfigLoader",
    "NoSQLConnectionEntry",
    "PoolMetrics",
    "QueryLogger",
    "SQLDriver",
    "SqlDaoException",
    "__version__",
]
