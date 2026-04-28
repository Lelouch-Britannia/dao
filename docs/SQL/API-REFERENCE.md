# SQL DAO — API Reference

**Version**: 2.0.1  
**Last Updated**: 2026-02-19

---

## Table of Contents

- [Installation](#installation)
- [Quick Start](#quick-start)
- [Configuration Layer](#configuration-layer)
- [Connector Layer](#connector-layer)
- [DAO Layer](#dao-layer)
- [Driver Layer](#driver-layer)
- [Error Handling](#error-handling)
- [Enums & Constants](#enums--constants)
- [Usage Examples](#usage-examples)

---

## Installation

```bash
# Install with uv
uv add daolib

# Or with specific database drivers
uv add daolib[postgresql]  # PostgreSQL support
uv add daolib[mysql]        # MySQL support
uv add daolib[sql-server]   # SQL Server support
uv add daolib[all]          # All drivers
```

**Core Dependencies**:

- SQLAlchemy >= 2.0
- PyYAML >= 6.0
- Pandas >= 2.0

**Optional Database Drivers**:

- `postgresql`: psycopg2-binary
- `mysql`: PyMySQL
- `sql-server`: pyodbc

---

## Quick Start

```python
from daolib import ConfigLoader, ConnectionFactory, BaseHelperSqlDao, InjectConnection

# 1. Load configuration
configs = ConfigLoader.load_from_yaml(
    config_path="config/development.yaml",
    passwords={"dev-primary": os.getenv("DB_PASSWORD")}
)

# 2. Initialize factory
factory = ConnectionFactory()
for config in configs:
    factory.register_database(config)

# 3. Define DAO
class UserDao(BaseHelperSqlDao):
    @InjectConnection(is_write=True)
    def create_user(self, connection, username: str):
        return self.insert(connection, "INSERT INTO users (username) VALUES (?)", [username])

    @InjectConnection(is_write=False)
    def get_users(self, connection):
        return self.read(connection, "SELECT * FROM users", [])

# 4. Use DAO
dao = UserDao(factory, default_label="dev-1-primary")
dao.create_user("john_doe")
users = dao.get_users()
```

---

## Configuration Layer

### ConfigLoader

**Purpose**: Load database configurations from YAML files or dictionaries.

#### Methods

#### `load_from_yaml(config_path, passwords)`

Load database configurations from YAML file.

**Parameters**:

- `config_path` (str | Path): Path to YAML configuration file
- `passwords` (dict[str, str]): Mapping of database labels to passwords

**Returns**: `list[DatabaseConfig]`

**Example**:

```python
configs = ConfigLoader.load_from_yaml(
    config_path=Path("config/production.yaml"),
    passwords={
        "prod-primary": os.getenv("DB_PASSWORD_WRITE"),
        "prod-secondary": os.getenv("DB_PASSWORD_READ")
    }
)
```

**YAML Format**:

```yaml
databases:
  dev-1-primary:
    system: postgresql
    host: localhost
    port: 5432
    database: mydb
    username: admin
    pool_size: 10
    max_overflow: 5
    use_ssl: true
    ssl_verify: true
```

#### `load(data, passwords)`

Load configurations from list of dictionaries.

**Parameters**:

- `data` (list[dict[Any, Any]]): List of configuration dictionaries
- `passwords` (dict[str, str]): Password mapping

**Returns**: `list[DatabaseConfig]`

---

### DatabaseConfig

**Purpose**: Wrapper for database configuration with label and metadata.

```python
DatabaseConfig(label: str, config: DbConnectionEntry, critical: bool = True)
```

**Parameters**:

- `label` (str): Database label (format: `{environment}-{number}-{role}` or `{environment}-{role}`,
  e.g., `dev-1-primary`, `prod-primary`)
- `config` (DbConnectionEntry): Connection configuration
- `critical` (bool): Whether database is critical for health checks

**Properties**:

- `label` (str): Database label
- `config` (DbConnectionEntry): Connection entry
- `critical` (bool): Critical flag
- `env` (str): Extracted environment from label
- `role` (str): Extracted role from label
- `db_number` (int | None): Extracted database number from label (None for legacy format)
- `is_primary` (bool): True if role is PRIMARY
- `is_secondary` (bool): True if role is SECONDARY

---

### DbConnectionEntry

**Purpose**: Pydantic model for database connection parameters with validation.

```python
DbConnectionEntry(
    system: str,
    username: str,
    password: str,
    host: str,
    database: str,
    port: int,
    pool_size: int = 10,
    max_overflow: int = 5,
    pool_recycle: int = 3600,
    pool_timeout: int = 30,
    query_timeout: int = 180,
    use_ssl: bool = False,
    ssl_verify: bool = False,
    ssl_ca_path: str = "",
    trust_cert: bool = False,
    path: str = ""  # SQLite only
)
```

**Key Fields**:

| Field | Type | Default | Description |
|-------|------|---------|-------------|
| `system` | str | - | Database type: `postgresql`, `mysql`, `mssql`, `sqlite` |
| `username` | str | - | Database username |
| `password` | str | - | Database password (redacted in logs) |
| `host` | str | - | Database host |
| `port` | int | - | Database port (validated: 1-65535) |
| `database` | str | - | Database name |
| `pool_size` | int | 10 | Connection pool size |
| `max_overflow` | int | 5 | Max overflow connections |
| `pool_recycle` | int | 3600 | Seconds before connection recycled |
| `pool_timeout` | int | 30 | Seconds to wait for connection |
| `query_timeout` | int | 180 | Query timeout in seconds |
| `use_ssl` | bool | False | Enable SSL/TLS |
| `ssl_verify` | bool | False | Verify server certificate |
| `ssl_ca_path` | str | "" | Path to CA certificate |
| `trust_cert` | bool | False | Trust server cert without validation (MSSQL only) |
| `odbc_driver` | dict | {} | MSSQL only: ODBC driver config. Auto-defaults to `{"driver": "ODBC Driver 18 for SQL Server"}` if not provided. Override to use a different driver version. |

**Properties**:

- `connection_string` (str): Database-specific connection string. Format varies by dialect:
  - **PostgreSQL/MySQL**: URI format — `dialect+driver://user:pass@host:port/db` (credentials URL-encoded)
  - **MSSQL**: ODBC format —
    `mssql+pyodbc://?odbc_connect=DRIVER={...};SERVER=host,port;DATABASE=db;UID=...;PWD=...`
    (note: port uses comma, not colon). SSL parameters (`Encrypt`, `TrustServerCertificate`)
    are embedded in the ODBC string directly.
  - **SQLite**: File path — `sqlite:////path/to/file.db`
- `dialect` (str): SQLAlchemy dialect name

**Methods**:

#### `safe_host_label()`

Returns log-safe host identifier (host:port).

**Returns**: `str`

---

## Connector Layer

### ConnectionFactory

**Purpose**: Instance-based registry for managing multiple database connections.

```python
factory = ConnectionFactory()
```

**Methods**:

#### `register_database(config)`

Register a new database connection.

**Parameters**:

- `config` (DatabaseConfig): Database configuration

**Raises**:

- `ValueError`: If label already registered

**Example**:

```python
factory.register_database(DatabaseConfig(
    label="prod-1-primary",
    config=db_entry,
    critical=True
))
```

#### `get_database(label)`

Get database connection by label.

**Parameters**:

- `label` (str): Database label

**Returns**: `DatabaseConnection`

**Raises**:

- `KeyError`: If label not registered

**Example**:

```python
db_conn = factory.get_database("prod-1-primary")
```

#### `unregister_database(label)`

Unregister and dispose database connection.

**Parameters**:

- `label` (str): Database label

**Raises**:

- `KeyError`: If label not registered

#### `dispose_all()`

Gracefully dispose all registered databases. Idempotent and best-effort (logs errors but doesn't raise).

**Example**:

```python
# Cleanup on application shutdown
factory.dispose_all()
```

#### `health_check(timeout=5)`

Perform parallel health checks on all registered databases with per-database timeout.

**Parameters**:

- `timeout` (int): Timeout in seconds per database (not global)

**Returns**: `dict[str, HealthStatus]`

**Behavior**:

- Each database gets the full timeout duration independently
- Slow databases are marked unhealthy individually without affecting others
- Returns timeout-specific error messages for databases that exceed timeout

**Example**:

```python
health_status = factory.health_check(timeout=10)
for label, status in health_status.items():
    print(f"{label}: {status.status} ({status.latency_ms}ms)")
    if status.error:
        print(f"  Error: {status.error}")
```

#### `get_all_metrics()`

Get pool metrics for all registered databases.

**Returns**: `dict[str, PoolMetrics]`

**Example**:

```python
metrics = factory.get_all_metrics()
for label, pool in metrics.items():
    print(f"{label}: {pool.checked_out}/{pool.pool_size} in use")
```

#### `get_host_pool_summary(host_label)`

Aggregate pool metrics for all labels pointing to same database instance.

**Parameters**:

- `host_label` (str): Host identifier (e.g., `db.prod.com:5432`)

**Returns**: `dict[str, Any]` with keys:

- `host` (str): Host label
- `labels` (list[str]): Labels using this host
- `total_pool_size` (int): Sum of pool sizes
- `total_checked_out` (int): Total active connections
- `total_checked_in` (int): Total available connections
- `total_overflow` (int): Total overflow connections
- `total_connections` (int): Total connections

**Example**:

```python
summary = factory.get_host_pool_summary("db.prod.example.com:5432")
print(f"Total connections to {summary['host']}: {summary['total_connections']}")
```

---

### DatabaseConnection

**Purpose**: Manages single SQLAlchemy engine for one labeled database with lazy initialization.

```python
DatabaseConnection(label: str, config: DbConnectionEntry, critical: bool = True)
```

**Note**: Engine is created lazily on first `get_connection()` call.

**Methods**:

#### `get_connection()`

Get database connection from engine pool.

**Returns**: `sqlalchemy.engine.Connection`

**Raises**:

- `SqlDaoException`: If connection cannot be acquired

**Example**:

```python
db_conn = factory.get_database("prod-1-primary")
with db_conn.get_connection() as conn:
    result = conn.execute(text("SELECT * FROM users"))
```

#### `check_health()`

Perform health check with latency measurement.

**Returns**: `HealthStatus`

**Example**:

```python
health = db_conn.check_health()
if health.status == "healthy":
    print(f"DB healthy, latency: {health.latency_ms}ms")
else:
    print(f"DB unhealthy: {health.error}")
```

#### `get_pool_metrics()`

Get current pool metrics.

**Returns**: `PoolMetrics`

**Example**:

```python
metrics = db_conn.get_pool_metrics()
print(f"Pool: {metrics.checked_out}/{metrics.pool_size} in use")
```

#### `dispose()`

Dispose engine and reset state. Idempotent.

**Example**:

```python
db_conn.dispose()
```

---

### PoolMetrics

**Purpose**: Connection pool metrics dataclass.

| Field | Type | Description |
|-------|------|-------------|
| `host_label` | str | Database host:port |
| `label` | str | Database label |
| `pool_size` | int | Configured pool size |
| `checked_out` | int | Currently active connections |
| `checked_in` | int | Available connections in pool |
| `overflow` | int | Overflow connections created |
| `total` | int | Total connections (pool + overflow) |

---

### HealthStatus

**Purpose**: Health check result Pydantic model.

#### Fields

| Field | Type | Description |
|-------|------|-------------|
| `label` | str | Database label |
| `status` | str | Health status: `healthy`, `unhealthy`, or `degraded` |
| `latency_ms` | float \| None | Connection latency (None if unhealthy) |
| `error` | str \| None | Error message if unhealthy |
| `critical` | bool | Whether database is critical |

---

## DAO Layer

### BaseHelperSqlDao

**Purpose**: Base DAO class for raw SQL execution with automatic exception wrapping.

```python
BaseHelperSqlDao(factory: ConnectionFactory, default_label: str | None = None)
```

**Parameters**:

- `factory` (ConnectionFactory): Connection factory instance
- `default_label` (str | None): Default database label for `@InjectConnection`

**Attributes**:

- `factory` (ConnectionFactory): Factory instance
- `default_label` (str | None): Default label

**Methods**:

#### `read(connection, query, params)`

Execute SELECT query and return all rows.

**Parameters**:

- `connection` (Connection): SQLAlchemy connection (injected by decorator)
- `query` (str): SQL query with `?` placeholders
- `params` (list[Any]): List of parameter values

**Returns**: `list[Row]`

**Raises**: `SqlDaoException` with appropriate `DaoErrorCode`

**Example**:

```python
@InjectConnection(is_write=False)
def get_users(self, connection):
    return self.read(connection, "SELECT * FROM users WHERE age > ?", [18])
```

#### `insert(connection, query, params)`

Execute INSERT query and return result.

**Parameters**:

- `connection` (Connection): SQLAlchemy connection
- `query` (str): SQL query with `?` placeholders
- `params` (list[Any]): Parameter values

**Returns**: `CursorResult` (with `.rowcount`, `.lastrowid`)

**Raises**: `SqlDaoException`

**Example**:

```python
@InjectConnection(is_write=True)
def create_user(self, connection, username, email):
    result = self.insert(
        connection,
        "INSERT INTO users (username, email) VALUES (?, ?)",
        [username, email]
    )
    return result.lastrowid
```

#### `update(connection, query, params)`

Execute UPDATE query and return result.

**Parameters**:

- `connection` (Connection): SQLAlchemy connection
- `query` (str): SQL query
- `params` (list[Any]): Parameter values

**Returns**: `CursorResult`

**Raises**: `SqlDaoException`

**Example**:

```python
@InjectConnection(is_write=True)
def update_email(self, connection, user_id, new_email):
    result = self.update(
        connection,
        "UPDATE users SET email = ? WHERE id = ?",
        [new_email, user_id]
    )
    return result.rowcount
```

#### `delete(connection, query, params)`

Execute DELETE query and return result.

**Parameters**:

- `connection` (Connection): SQLAlchemy connection
- `query` (str): SQL query
- `params` (list[Any]): Parameter values

**Returns**: `CursorResult`

**Raises**: `SqlDaoException`

**Example**:

```python
@InjectConnection(is_write=True)
def delete_user(self, connection, user_id):
    result = self.delete(
        connection,
        "DELETE FROM users WHERE id = ?",
        [user_id]
    )
    return result.rowcount
```

#### `insert_and_retrieve_data(connection, query, params)`

Execute INSERT with RETURNING clause and fetch rows.

**Parameters**:

- `connection` (Connection): SQLAlchemy connection
- `query` (str): SQL query with RETURNING
- `params` (list[Any]): Parameter values

**Returns**: `list[Row]`

**Raises**: `SqlDaoException`

**Example**:

```python
@InjectConnection(is_write=True)
def create_user_and_return(self, connection, username):
    rows = self.insert_and_retrieve_data(
        connection,
        "INSERT INTO users (username) VALUES (?) RETURNING id, username, created_at",
        [username]
    )
    return rows[0] if rows else None
```

---

### InjectConnection (Decorator)

**Purpose**: Decorator that injects SQLAlchemy connections and manages transactions automatically.

```python
@InjectConnection(
    is_write: bool = False,
    db_label: str | None = None,
    query_timeout: int | None = None
)
```

**Parameters**:

| Parameter | Type | Default | Description |
|-----------|------|---------|-------------|
| `is_write` | bool | False | If True, wraps in transaction with commit/rollback |
| `db_label` | str \| None | None | Database label (uses DAO's `default_label` if None) |
| `query_timeout` | int \| None | None | Query timeout in seconds (read operations only) |

#### Behavior

**Write Operations** (`is_write=True`):

- Opens explicit transaction with `conn.begin()`
- Automatically commits on success
- Automatically rolls back on exception
- Connection returned to pool after

**Read Operations** (`is_write=False`):

- Sets isolation level to `READ UNCOMMITTED` (dirty reads)
- No explicit transaction
- Optional query timeout (dialect-specific):
  - **PostgreSQL**: `SET LOCAL statement_timeout = N ms`
  - **MySQL**: `SET SESSION MAX_EXECUTION_TIME = N ms`
  - **MSSQL**: `query_timeout` is **not applied** — no query-level timeout command is issued.
    Timeout must be configured at the ODBC driver or connection string level.
- Connection returned to pool after

#### Examples

**Basic Usage**:

```python
class UserDao(BaseHelperSqlDao):
    def __init__(self, factory):
        super().__init__(factory, default_label="prod-primary")

    @InjectConnection(is_write=True)
    def create_user(self, connection, username):
        return self.insert(connection, "INSERT INTO users (username) VALUES (?)", [username])

    @InjectConnection(is_write=False)
    def get_users(self, connection):
        return self.read(connection, "SELECT * FROM users", [])
```

**Explicit Label Routing**:

```python
@InjectConnection(is_write=False, db_label="prod-secondary")
def expensive_analytics_query(self, connection):
    return self.read(connection, "SELECT * FROM large_table", [])
```

**Query Timeout**:

```python
@InjectConnection(is_write=False, query_timeout=10)
def search_users(self, connection, term):
    return self.read(connection, "SELECT * FROM users WHERE name LIKE ?", [f"%{term}%"])
```

**Manual Connection Injection** (for testing):

```python
# Bypass decorator, inject connection directly
db_conn = factory.get_database("test-db")
with db_conn.get_connection() as conn:
    with conn.begin():
        result = dao.create_user(conn, "test_user")
        conn.rollback()  # Rollback test data
```

---

## Driver Layer

### SQLDriver

**Purpose**: Create SQLAlchemy engine with connection validation and query logging.

```python
SQLDriver(config: DbConnectionEntry, label: str)
```

**Parameters**:

- `config` (DbConnectionEntry): Database configuration
- `label` (str): Database label

**Methods**:

#### `connect()`

Create and validate SQLAlchemy engine.

**Returns**: `sqlalchemy.engine.Engine`

**Raises**: `SqlDaoException` with `InfraErrorCode`

**Behavior**:

1. Build connection string from config (PostgreSQL/MySQL: URI + SSL query params via
   `build_ssl_query_params()`; MSSQL: ODBC string with SSL embedded —
   `build_ssl_query_params()` returns `""` for MSSQL)
2. Create engine with pool parameters
3. Register `SQLQueryLogger` event listeners (with defensive None handling for statement parameters)
4. Perform fail-fast ping (`SELECT 1`)
5. Log initialization events

**Note**: `SQLQueryLogger` uses defensive None handling `(statement or "").encode()` for statement hashing.
This handles cases where SQLAlchemy passes `None` during internal operations like health checks.

**Example**:

```python
driver = SQLDriver(config=db_entry, label="prod-1-primary")
engine = driver.connect()
```

#### `disconnect()`

Dispose engine and clear state. Idempotent.

**Example**:

```python
driver.disconnect()
```

---

## Error Handling

> **Note**: For complete error handling architecture, exception wrapping flows, and design
> decisions, see the [Technical Design Document](TDD.md#4-error-handling-architecture).

### SqlDaoException

**Purpose**: Exception for SQL database failures at both driver and DAO layers.

```python
SqlDaoException(
    err_code: InfraErrorCode | DaoErrorCode,
    msg: str,
    original_exception: Exception | None = None
)
```

**Attributes**:

- `err_code` (InfraErrorCode | DaoErrorCode): Structured error code
- `msg` (str): Human-readable message
- `original_exception` (Exception | None): Original exception

#### Usage

```python
try:
    dao.create_user("john_doe")
except SqlDaoException as e:
    if e.err_code == DaoErrorCode.INTEGRITY_ERROR:
        print("User already exists")
    elif e.err_code == InfraErrorCode.NET_TIMEOUT:
        print("Database connection timeout")
    else:
        print(f"Database error: {e.msg}")
```

> **Note**: For complete error code reference tables, see the [Technical Design Document Appendix](TDD.md#appendix-error-code-reference).

---

## Enums & Constants

### DatabaseType

**Purpose**: Supported database types with metadata.

| Type | Value | Schema | Default Port |
|------|-------|--------|--------------|
| `POSTGRESQL` | `postgresql` | `postgresql+psycopg2://` | 5432 |
| `MYSQL` | `mysql` | `mysql+pymysql://` | 3306 |
| `SQL_SERVER` | `mssql` | `mssql+pyodbc://` | 1433 |
| `SQLITE` | `sqlite` | `sqlite:///` | 0 |

**Properties**:

- `schema` (str): SQLAlchemy URI schema
- `default_port` (int): Default port number

**Methods**:

#### `from_string(db_type)`

Convert string to DatabaseType enum.

**Parameters**:

- `db_type` (str): Database type string

**Returns**: `DatabaseType`

**Example**:

```python
from daolib import Constants

db_type = Constants.DatabaseType.from_string("postgresql")
print(db_type.schema)  # "postgresql+psycopg2://"
print(db_type.default_port)  # 5432
```

---

### Environment

**Purpose**: Deployment environment normalization.

**Values**:

- `DEVELOPMENT`
- `STAGING`
- `PRODUCTION`

**Methods**:

#### `normalize(env_str)`

Parse and normalize environment string.

**Parameters**:

- `env_str` (str): Environment string (case-insensitive)

**Returns**: `Environment`

**Example**:

```python
from daolib import Environment

env = Environment.normalize("prod")  # Returns Environment.PRODUCTION
env = Environment.normalize("dev")   # Returns Environment.DEVELOPMENT
```

---

### DatabaseRole

**Purpose**: Database role identification (read/write separation).

**Values**:

- `PRIMARY` (read-write)
- `SECONDARY` (read-only)

**Methods**:

#### `normalize(role_str)`

Parse and normalize role string.

**Parameters**:

- `role_str` (str): Role string (case-insensitive)

**Returns**: `DatabaseRole`

**Example**:

```python
from daolib import DatabaseRole

role = DatabaseRole.normalize("primary")  # Returns DatabaseRole.PRIMARY
role = DatabaseRole.normalize("read")     # Returns DatabaseRole.SECONDARY
```

---

## Usage Examples

### Basic Setup

```python
import os
from pathlib import Path
from daolib import ConfigLoader, ConnectionFactory

# Load configuration
configs = ConfigLoader.load_from_yaml(
    config_path=Path("config/development.yaml"),
    passwords={"dev-primary": os.getenv("DB_PASSWORD")}
)

# Initialize factory
factory = ConnectionFactory()

# Register databases
for config in configs:
    factory.register_database(config)

# Health check
health = factory.health_check()
for label, status in health.items():
    print(f"{label}: {status.status}")
```

---

### Direct Factory Usage

```python
from daolib import ConnectionFactory, InjectConnection
from sqlalchemy import text

class UserService:
    def __init__(self, factory: ConnectionFactory):
        self.factory = factory

    @InjectConnection(is_write=True, db_label="prod-1-primary")
    def create_user(self, connection, username: str, email: str):
        query = text("INSERT INTO users (username, email) VALUES (:user, :email)")
        result = connection.execute(query, {"user": username, "email": email})
        return result.rowcount

    @InjectConnection(is_write=False, db_label="prod-1-primary")
    def get_user(self, connection, username: str):
        query = text("SELECT * FROM users WHERE username = :user")
        result = connection.execute(query, {"user": username})
        return result.fetchone()

# Usage
service = UserService(factory)
service.create_user("john_doe", "john@example.com")
user = service.get_user("john_doe")
```

---

### Custom DAO Pattern

```python
from daolib import BaseHelperSqlDao, InjectConnection

class UserDao(BaseHelperSqlDao):
    def __init__(self, factory):
        super().__init__(factory, default_label="prod-primary")

    @InjectConnection(is_write=True)
    def create_user(self, connection, username: str, email: str):
        return self.insert(
            connection,
            "INSERT INTO users (username, email) VALUES (?, ?)",
            [username, email]
        )

    @InjectConnection(is_write=False)
    def get_user_by_username(self, connection, username: str):
        rows = self.read(
            connection,
            "SELECT * FROM users WHERE username = ?",
            [username]
        )
        return rows[0] if rows else None

    @InjectConnection(is_write=False)
    def get_all_users(self, connection):
        return self.read(connection, "SELECT * FROM users ORDER BY created_at DESC", [])

    @InjectConnection(is_write=True)
    def update_email(self, connection, username: str, new_email: str):
        result = self.update(
            connection,
            "UPDATE users SET email = ?, updated_at = NOW() WHERE username = ?",
            [new_email, username]
        )
        return result.rowcount

    @InjectConnection(is_write=True)
    def delete_user(self, connection, username: str):
        result = self.delete(
            connection,
            "DELETE FROM users WHERE username = ?",
            [username]
        )
        return result.rowcount

# Usage
dao = UserDao(factory)
dao.create_user("jane_doe", "jane@example.com")
user = dao.get_user_by_username("jane_doe")
dao.update_email("jane_doe", "jane.new@example.com")
```

---

### Health Checks & Metrics

```python
# Health check all databases
health_status = factory.health_check(timeout=10)

for label, status in health_status.items():
    if status.status == "healthy":
        print(f"✓ {label}: {status.latency_ms}ms")
    else:
        print(f"✗ {label}: {status.error}")

# Get pool metrics
metrics = factory.get_all_metrics()
for label, pool in metrics.items():
    utilization = (pool.checked_out / pool.pool_size) * 100
    print(f"{label}: {pool.checked_out}/{pool.pool_size} ({utilization:.1f}% utilized)")

# Host-level aggregation
summary = factory.get_host_pool_summary("db.prod.example.com:5432")
print(f"Total connections to {summary['host']}: {summary['total_connections']}")
print(f"Labels: {', '.join(summary['labels'])}")
```

---

### Manual Connection Management

```python
# For testing: explicit transaction control
def test_user_creation():
    db_conn = factory.get_database("test-db")
    dao = UserDao(factory)

    with db_conn.get_connection() as conn:
        with conn.begin():
            # Inject connection manually (bypasses decorator)
            dao.create_user(conn, "test_user", "test@example.com")

            # Verify
            user = dao.get_user_by_username(conn, "test_user")
            assert user is not None

            # Rollback test data
            conn.rollback()

# Batch operations with shared transaction
def batch_insert_users(dao, users):
    db_conn = factory.get_database("prod-primary")

    with db_conn.get_connection() as conn:
        with conn.begin():
            for username, email in users:
                dao.create_user(conn, username, email)
            # Automatic commit on context exit
```

---
