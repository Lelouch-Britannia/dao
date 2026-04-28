"""
Configuration module for SQL Database Connectivity.

Encapsulates credentials, connection parameters, pooling settings, and URI generation.
Supports PostgreSQL, MySQL, SQLite, and SQL Server with industry-standard SSL/TLS handling.
"""

import logging
from abc import ABC, abstractmethod
from pathlib import Path
from typing import Any
from urllib.parse import quote_plus

from pydantic import BaseModel, Field, field_validator, model_validator

from daolib.constants import Constants

logger = logging.getLogger(__name__)

# Constants for validation
MAX_PORT_NUMBER = 65535
MAX_POOL_SIZE = 100
CRITICAL_POOL_SIZE = 50
MAX_DB_NUMBER = 99
MIN_DB_NUMBER = 1


class DbConnectionEntry(BaseModel):
    """
    Data carrier for SQL database connection parameters.

    Decouples configuration loading (YAML/Env) from Driver usage.

    Enforces validation rules:
    - Driver type must be supported (PostgreSQL, MySQL, SQLite, SQL Server)
    - Pool parameters must be valid (size > 0, overflow >= 0)
    - SSL/TLS parameters must be non-conflicting
    - Credentials required except for SQLite
    - Special handling for each driver type

    Provides safe connection string generation with:
    - URL-encoded credentials (handles special chars: @, :, /)
    - Driver-specific URI schemes
    - Optional SSL/TLS query parameter building
    - Password redaction in logs/repr
    """

    system: str
    username: str
    password: str
    host: str
    database: str
    port: int = Field(ge=0, description="Port number for DB connection (0 for SQLite)")

    # Pooling & Timeouts (SQLAlchemy engine parameters)
    pool_size: int = Field(
        default=10,
        gt=0,
        description="Number of connections to keep in the pool",
    )
    path: str = ""  # SQLite file path (absolute path, e.g., /var/lib/app/data.db)
    max_overflow: int = Field(
        default=5,
        ge=0,
        description="Max overflow connections when pool is exhausted",
    )
    pool_recycle: int = Field(
        default=3600,
        ge=0,
        description="Seconds after which a connection is recycled",
    )
    pool_timeout: int = Field(
        default=30,
        gt=0,
        description="Seconds to wait for a connection from the pool before timing out",
    )
    server_selection_timeout_ms: int = Field(
        default=5000,
        gt=0,
        description="MongoDB server selection timeout in milliseconds",
    )
    query_timeout: int = Field(
        default=180,
        gt=0,
        description="Query timeout in seconds for SELECT queries (default: 3 minutes for large result sets)",
    )

    # SQLAlchemy feature
    pool_pre_ping: bool = True  # Verify connection health before reusing from pool

    # Advanced Options
    odbc_driver: dict[str, str] = Field(
        default_factory=dict,
    )  # SQL Server ODBC driver config

    # SSL/TLS Configuration (for secure connections)
    # - use_ssl: Enable SSL/TLS encryption
    # - ssl_verify: Validate server certificate against CA
    # - ssl_ca_path: Path to CA certificate file (for custom/self-signed certs)
    # - trust_cert: Skip certificate validation (SQL Server only, not recommended)
    #
    # Common patterns:
    # Production:     use_ssl=True, ssl_verify=True, ssl_ca_path="" (uses system CA)
    # Custom CA:      use_ssl=True, ssl_verify=True, ssl_ca_path="/path/to/ca.pem"
    # Self-signed:    use_ssl=True, ssl_verify=False, trust_cert=True (SQL Server)
    # Plaintext dev:  use_ssl=False (not secure, development only)

    # use_ssl=True → SSL is ON
    #    ├─ ssl_verify=True → VALIDATE the certificate
    #    │   └─ ssl_ca_path="/path/to/ca.pem" → Against THIS CA (or system default if "")
    #    │
    #    └─ ssl_verify=False → DON'T VALIDATE
    #        └─ trust_cert=True → Accept it anyway (SQL Server)

    use_ssl: bool = Field(
        default=False,
        description="Whether to use SSL/TLS for the connection",
    )
    ssl_verify: bool = Field(
        default=False,
        description="Whether to verify the server's SSL certificate",
    )
    ssl_ca_path: str = ""

    # SQL server specific
    trust_cert: bool = Field(
        default=False,
        description="For SQL Server: whether to trust the server certificate without validation",
    )

    @field_validator("port")
    @classmethod
    def validate_port_range(cls, v: int) -> int:
        """Validate port is in valid range (0-65535)."""
        if v < 0 or v > MAX_PORT_NUMBER:
            msg = f"Port number must be between 0 and {MAX_PORT_NUMBER}, got {v}"
            raise ValueError(msg)
        return v

    @model_validator(mode="after")
    def validate_pool_coherence(self) -> "DbConnectionEntry":
        """Validate pool parameter relationships based on database type."""
        normalized_system = self.system.lower()

        # SQLite-specific validation (file-based, SingletonThreadPool)
        if normalized_system == Constants.DatabaseType.SQLITE.value:
            # SQLite only supports pool_size with SingletonThreadPool
            if self.pool_size > 1:
                msg = f"SQLite pool_size must be 1 (got {self.pool_size}). File-based locking prevents concurrency."
                raise ValueError(msg)
            # Skip pool_timeout/pool_recycle validation for SQLite
            return self

        # Network databases: full pool validation
        total = self.pool_size + self.max_overflow
        if total > MAX_POOL_SIZE:
            msg = f"Total pool capacity ({total}) exceeds recommended max ({MAX_POOL_SIZE}). This may exhaust DB server connections."
            raise ValueError(msg)

        # Pool timeout coherence (only for network databases)
        if self.pool_timeout > self.pool_recycle:
            msg = f"pool_timeout ({self.pool_timeout}s) should be less than pool_recycle ({self.pool_recycle}s) to allow graceful recycling."
            raise ValueError(msg)

        # Warning for large pools
        if self.pool_size > CRITICAL_POOL_SIZE:
            logger.warning(
                "Large pool_size (%d) detected. This may indicate over-provisioning.",
                self.pool_size,
            )

        return self

    @model_validator(mode="after")
    def validate_system_specific_config(self) -> "DbConnectionEntry":  # noqa: C901
        """
        Validate system-specific configuration (Pydantic v2 hook).

        Raises ValueError on validation failures.
        """
        # Validate system type
        normalized_system = self.system.lower()
        valid_types = [dt.value for dt in Constants.DatabaseType]
        if normalized_system not in valid_types:
            msg = f"Unsupported database type: {self.system}. Supported types: {', '.join(valid_types)}"
            raise ValueError(msg)

        # SSL/TLS validation
        if (
            self.use_ssl
            and self.ssl_verify
            and self.ssl_ca_path
            and not Path(self.ssl_ca_path).exists()
        ):
            msg = f"SSL CA certificate path does not exist: {self.ssl_ca_path}"
            raise ValueError(msg)

        # Conflict check: trust_cert and ssl_verify cannot both be True
        if self.trust_cert and self.ssl_verify:
            raise ValueError(
                "Conflicting options: trust_cert (skip verification) and "
                "ssl_verify (enforce verification) cannot both be True",
            )

        # SQLite-specific validation
        if normalized_system == Constants.DatabaseType.SQLITE.value:
            if self.port != 0:
                msg = f"SQLite does not use port numbers. Got: {self.port}. Set port=0."
                raise ValueError(msg)
            if self.username or self.password:
                raise ValueError(
                    "SQLite does not support authentication. username and password must be empty.",
                )
            if not self.path:
                raise ValueError(
                    "SQLite requires a 'path' parameter pointing to the database file. Example: '/var/lib/app/data.db'",
                )
        else:
            # Non-SQLite databases require credentials and valid port
            if not self.username or not self.password:
                msg = f"{self.system} requires username and password credentials"
                raise ValueError(msg)
            if self.port <= 0:
                msg = f"{self.system} requires a valid port number (got {self.port})"
                raise ValueError(msg)

        # SQL Server ODBC driver default
        if (
            normalized_system == Constants.DatabaseType.SQL_SERVER.value
            and not self.odbc_driver
        ):
            self.odbc_driver = {"driver": "ODBC Driver 18 for SQL Server"}

        return self

    @property
    def connection_string(self) -> str:
        """
        Build a SQL connection string with safe URL encoding.

        Centralizes logic to avoid 'Double URI' anti-pattern.

        Process:
        1. URL-encodes credentials to handle special characters (@, :, /, %)
        2. Selects driver-specific URI schema (PostgreSQL+psycopg2, mysql+pymysql, etc.)
        3. Combines: schema + auth + host:port + database

        SSL/TLS parameters are NOT included here (use build_ssl_query_params() separately).

        Examples:
            PostgreSQL: postgresql+psycopg2://user%40domain:pass%40123@localhost:5432/mydb
            MySQL: mysql+pymysql://admin:secret@db.example.com:3306/production
            SQLite: sqlite:////var/lib/app/data.db
            SQL Server: mssql+pyodbc:///?odbc_connect=DRIVER=...;SERVER=...;DATABASE=...

        Returns:
            str: Complete connection string without SSL query parameters

        Raises:
            ValueError: If system is not supported

        """
        normalized_system = self.system.lower()

        if normalized_system == Constants.DatabaseType.SQLITE.value:
            # SQLite uses file paths, not host:port/database format
            return f"{Constants.DatabaseType.from_string(normalized_system).schema}{self.path}"

        if normalized_system == Constants.DatabaseType.SQL_SERVER.value:
            # SQL Server uses ODBC connection string format (not URI format)
            # Build native ODBC connection string with SSL/TLS parameters
            driver_name = self.odbc_driver.get(
                "driver",
                "ODBC Driver 18 for SQL Server",
            )

            # Build connection string parts (defensive: handle None values)
            params = [
                f"DRIVER={{{driver_name}}}",
                f"SERVER={self.host},{self.port}",  # SQL Server uses comma for port
                f"DATABASE={self.database}",
                f"UID={self.username or ''}",
                f"PWD={self.password or ''}",
            ]

            # Add SSL/TLS parameters for SQL Server
            if self.use_ssl:
                params.append("Encrypt=yes")
                if self.trust_cert:
                    params.append("TrustServerCertificate=yes")
                else:
                    params.append("TrustServerCertificate=no")
            else:
                params.append("Encrypt=no")

            # Combine into ODBC connection string
            odbc_string = ";".join(params)

            # URL-encode the entire ODBC connection string
            encoded_odbc = quote_plus(odbc_string)

            # Return in SQLAlchemy ODBC format
            return f"{Constants.DatabaseType.from_string(normalized_system).schema}?odbc_connect={encoded_odbc}"

        # Standard network databases (PostgreSQL, MySQL): build URI format
        auth_path = ""
        if self.username and self.password:
            # SAFETY: Always URL-encode credentials to handle special chars (@, :, /)
            # Ensure password is not None (defensive programming)
            safe_user = quote_plus(self.username)
            safe_pass = quote_plus(
                self.password or "",
            )  # Handle None password gracefully
            auth_path = f"{safe_user}:{safe_pass}@"

        host_part = f"{self.host}:{self.port}"

        return f"{Constants.DatabaseType.from_string(normalized_system).schema}{auth_path}{host_part}/{self.database}"

    def build_ssl_query_params(self) -> str:  # noqa: C901
        """
        Build optional SSL/TLS query parameters for the connection string.

        Note: SQL Server SSL parameters are handled in connection_string() directly.

        Driver-specific parameter mapping:

        PostgreSQL (psycopg2):
            - sslmode=require: Require SSL connection
            - sslrootcert=/path/to/ca.pem: Path to CA certificate
            - sslcertmode=verify-full: Full certificate validation

        MySQL (pymysql):
            - ssl_ca=/path/to/ca.pem: CA certificate path
            - ssl_verify_cert=True/False: Enable/disable cert verification

        Usage Pattern:
            config = DbConnectionEntry(..., use_ssl=True, ssl_verify=True)
            full_uri = config.connection_string + config.build_ssl_query_params()

        Returns:
            str: Query parameter string (e.g., "?sslmode=require&sslrootcert=...")
                 or empty string "" if no params configured

        """
        normalized_system = self.system.lower()
        params = []

        # SQL Server: All parameters handled in connection_string(), return empty
        if normalized_system == Constants.DatabaseType.SQL_SERVER.value:
            return ""

        # For other databases, only add params if SSL is enabled
        if self.use_ssl:
            if normalized_system == Constants.DatabaseType.POSTGRESQL.value:
                params.append("sslmode=require")
                if self.ssl_ca_path:
                    params.append(f"sslrootcert={self.ssl_ca_path}")
                if self.ssl_verify:
                    params.append("sslcertmode=verify-full")

            elif normalized_system == Constants.DatabaseType.MYSQL.value:
                if self.ssl_ca_path:
                    params.append(f"ssl_ca={self.ssl_ca_path}")
                if self.ssl_verify:
                    params.append("ssl_verify_cert=True")
                if self.trust_cert:
                    params.append("ssl_verify_cert=False")

        if params:
            return "?" + "&".join(params)
        return ""

    def safe_host_label(self) -> str:
        """
        Return a log-safe host identifier (no credentials).

        Compliant with Logging Standard Section 9.2.

        Use in log messages instead of connection_string to avoid leaking passwords.

        Example:
            logger.info(f"Connected to {config.safe_host_label()}")
            # Network DB Output: Connected to db.example.com:5432
            # SQLite Output: Connected to /var/lib/app/data.db

        """
        normalized_system = self.system.lower()
        if normalized_system == Constants.DatabaseType.SQLITE.value:
            return self.path
        return f"{self.host}:{self.port}"

    def __repr__(self) -> str:
        """
        SECURITY: Strict redaction of password in object representation.

        Prevents accidental leakage if config object is printed.

        Safe to use in logs and debug output - password is never included.
        Includes connection safety info: host, database, SSL status, pool size.

        Example:
            print(config)
            # Output: DbConnectionEntry(host='db.prod.com:5432',db='sales',
            #                           user='app_service',ssl=enabled,
            #                           pool=10-20)

        """
        ssl_status = "ssl=enabled" if self.use_ssl else "ssl=disabled"
        return (
            f"DbConnectionEntry("
            f"host='{self.safe_host_label()}',"
            f"db='{self.database}',"
            f"user='{self.username}',"
            f"{ssl_status},"
            f"pool={self.pool_size}-{self.max_overflow})"
        )


class AbstractDBDriver(ABC):
    @abstractmethod
    def connect(self) -> tuple[Any, Any]: ...

    @abstractmethod
    def disconnect(self) -> None: ...
