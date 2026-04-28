from __future__ import annotations

from enum import Enum, IntEnum, unique
from typing import ClassVar


class Constants:
    class DBConstants:
        """Database-related constants."""

        # YAML structure keys
        system = "system"
        username = "username"
        host = "host"
        port = "port"
        database = "database"
        pool_size = "pool_size"
        max_overflow = "max_overflow"
        pool_recycle = "pool_recycle"
        pool_timeout = "pool_timeout"
        server_selection_timeout_ms = "server_selection_timeout_ms"
        query_timeout = "query_timeout"
        ssl_verify = "ssl_verify"
        ssl_ca_path = "ssl_ca_path"
        trust_cert = "trust_cert"
        use_ssl = "use_ssl"

        # NoSQL-specific keys
        min_pool_size = "min_pool_size"
        max_pool_size = "max_pool_size"
        use_srv = "use_srv"

    # Database type metadata: (schema, default_port)
    _DB_TYPE_METADATA: ClassVar[dict[str, tuple[str, int]]] = {
        "postgresql": ("postgresql+psycopg2://", 5432),
        "mysql": ("mysql+pymysql://", 3306),
        "sqlite": ("sqlite:///", 0),
        "mssql": ("mssql+pyodbc://", 1433),
        "mongodb": ("mongodb://", 27017),
    }

    class DatabaseType(str, Enum):
        """Supported database types with associated connection metadata.

        Consolidates database type identification with URI schema and default port.
        Single source of truth for all database-specific configuration.
        """

        POSTGRESQL = "postgresql"
        MYSQL = "mysql"
        SQLITE = "sqlite"
        SQL_SERVER = "mssql"
        MONGODB = "mongodb"

        @property
        def schema(self) -> str:
            """Get URI schema prefix for this database type.

            Returns:
                URI schema string (e.g., 'postgresql+psycopg2://', 'mongodb://')

            """
            return Constants._DB_TYPE_METADATA[self.value][0]

        @property
        def default_port(self) -> int:
            """Get default port for this database type.

            Returns:
                Default port number (0 for SQLite)

            """
            return Constants._DB_TYPE_METADATA[self.value][1]

        @classmethod
        def from_string(cls, db_type: str) -> Constants.DatabaseType:
            """Convert string to DatabaseType enum.

            Args:
                db_type: Database type string (e.g., 'postgresql', 'mysql', 'mssql')

            Returns:
                DatabaseType enum member

            Raises:
                ValueError: If database type is not supported

            Example:
                db_type = DatabaseType.from_string("postgresql")
                schema = db_type.schema  # "postgresql+psycopg2://"
                port = db_type.default_port  # 5432

            """
            normalized = db_type.lower().strip()
            if normalized not in Constants._DB_TYPE_METADATA:
                msg = f"Unsupported database type: {db_type}"
                raise ValueError(msg)
            return cls(normalized)


@unique
class LogEvent(str, Enum):
    """Mandatory Event Taxonomy as per Section 7 of Logging Design Doc.

    These values populate the 'event.action' field.
    """

    # --- Service Events (Consumed by App, but defined here for consistency) ---
    HTTP_REQUEST = "http.request"

    # --- SQL Events (Section 7.3) ---
    SQL_INIT = "sql.init"
    SQL_PING = "sql.ping"
    SQL_POOL_READY = "sql.pool.ready"
    SQL_QUERY = "sql.query"
    SQL_CLOSE = "sql.close"

    # --- NoSQL / MongoDB Events (Section 7.2) ---
    MONGO_INIT = "mongo.init"
    MONGO_PING = "mongo.ping"
    MONGO_ODM_INIT = "mongo.odm.init"
    MONGO_QUERY = "mongo.query"
    MONGO_CLOSE = "mongo.close"


@unique
class LogOutcome(str, Enum):
    """Mandatory Outcome values as per Section 4.1.

    These values populate the 'event.outcome' field.
    """

    SUCCESS = "success"
    FAILURE = "failure"
    UNKNOWN = "unknown"


@unique
class InfraErrorCode(IntEnum):
    """Infrastructure-level error codes for Driver/Connector layer.

    Used by SQLDriver, MongoDriver, and connectors for infrastructure failures.
    These values populate the 'error.code' field in driver-level logs.

    Ranges:
    1000-1999: Configuration & Validation (Pre-flight)
    2000-2999: Network & Connectivity (Transient)
    3000-3999: Authentication & Permissions (Security)
    4000-4999: Application & Data Logic (Permanent)
    9000+:     System/Unknown
    """

    # --- 1000-1999: Configuration Errors ---
    CONF_INVALID = 1001  # Generic config issue
    CONF_MISSING_CREDS = 1002  # User/Pass missing
    CONF_SSL_ERROR = 1003  # TLS/Cert path invalid
    CONF_POOL_INVALID = 1004  # Min pool > Max pool, etc.

    # --- 2000-2999: Network/Connection Errors ---
    NET_UNREACHABLE = 2001  # Host down / ping failed
    NET_TIMEOUT = 2002  # ServerSelectionTimeoutError
    NET_DNS_FAILURE = 2003  # SRV lookup failed
    NET_CONN_REFUSED = 2004  # IP open, port closed
    NET_HANDSHAKE_FAIL = 2005  # Protocol mismatch

    # --- 3000-3999: Auth Errors ---
    AUTH_FAILURE = 3001  # Bad credentials
    AUTH_FORBIDDEN = 3002  # Creds OK, but DB access denied

    # --- 4000-4999: Application/ODM Errors ---
    ODM_INIT_FAIL = 4001  # Beanie/SQLAlchemy model registry failed
    QUERY_SYNTAX = 4002  # Bad SQL or Mongo query structure
    DATA_VALIDATION = 4003  # Schema validation failed

    # --- 9000+: Critical/Unknown ---
    UNKNOWN_FATAL = 9999


@unique
class DaoErrorCode(IntEnum):
    """DAO-level error codes for query execution failures.

    Used by BaseSqlDao when wrapping SQLAlchemy exceptions.
    Aligned with SQLAlchemy exception hierarchy.

    Ranges:
    50000-50099: Integrity/Constraint violations
    50100-50199: Operational/Connection issues
    50200-50299: Data/Type errors
    50300-50399: Programming/SQL syntax errors
    50900-50999: General/Unknown errors
    """

    # --- 50000-50099: Integrity Errors ---
    INTEGRITY_ERROR = 50090  # Foreign key, unique constraint violations
    INTEGRITY_SELECT = 50095  # Integrity error during SELECT (rare)

    # --- 50100-50199: Operational Errors ---
    OPERATIONAL_ERROR = 50091  # Connection lost, deadlock, lock timeout
    OPERATIONAL_SELECT = 50096  # Operational error during SELECT

    # --- 50200-50299: Data Errors ---
    DATA_ERROR = 50092  # Type mismatch, value out of range
    DATA_SELECT = 50097  # Data error during SELECT

    # --- 50300-50399: Programming Errors ---
    PROGRAMMING_ERROR = 50093  # SQL syntax error, table/column not found
    PROGRAMMING_SELECT = 50098  # Programming error during SELECT

    # --- 50400-50499: SQLAlchemy Errors ---
    SQLALCHEMY_ERROR = 50094  # Generic SQLAlchemy error

    # --- 50900-50999: General Errors ---
    UNKNOWN_ERROR = 50099  # Catch-all for unexpected exceptions


@unique
class DatabaseRole(str, Enum):
    """Database role types for multi-database support.

    Supports multiple aliases that map to canonical role values.
    """

    PRIMARY = "primary"  # Read/write capable database
    SECONDARY = "secondary"  # Read-only database

    @classmethod
    def normalize(cls, value: str) -> DatabaseRole:
        """Normalize alias or value to canonical DatabaseRole enum.

        Args:
            value: Role name or alias (e.g., 'primary', 'write', 'rw')

        Returns:
            DatabaseRole enum member

        Raises:
            ValueError: If value is not recognized

        """
        # Alias mappings to canonical values
        aliases = {
            "primary": cls.PRIMARY,
            "write": cls.PRIMARY,
            "rw": cls.PRIMARY,
            "secondary": cls.SECONDARY,
            "read": cls.SECONDARY,
            "readonly": cls.SECONDARY,
            "ro": cls.SECONDARY,
            "replica": cls.SECONDARY,
        }

        normalized = value.lower().strip()
        if normalized not in aliases:
            msg = f"Invalid database role '{value}'"
            raise ValueError(msg)
        return aliases[normalized]


@unique
class Environment(str, Enum):
    """Environment types for database configuration.

    Supports multiple aliases that map to canonical environment values.
    """

    PROD = "prod"  # Production environment
    DEV = "dev"  # Development environment
    STAGING = "staging"  # Staging environment
    REPLICA = "replica"  # Read replica

    @classmethod
    def normalize(cls, value: str) -> Environment:
        """Normalize alias or value to canonical Environment enum.

        Args:
            value: Environment name or alias (e.g., 'production', 'prod', 'dev')

        Returns:
            Environment enum member

        Raises:
            ValueError: If value is not recognized

        """
        # Alias mappings to canonical values
        aliases = {
            "prod": cls.PROD,
            "production": cls.PROD,
            "dev": cls.DEV,
            "development": cls.DEV,
            "staging": cls.STAGING,
            "stage": cls.STAGING,
            "replica": cls.REPLICA,
        }

        normalized = value.lower().strip()
        if normalized not in aliases:
            msg = f"Invalid environment '{value}'"
            raise ValueError(msg)
        return aliases[normalized]
