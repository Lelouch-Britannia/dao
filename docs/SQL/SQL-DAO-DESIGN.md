# SQL DAO — Technical Design Document

**Version**: 2.0.1  
**Author**: Mayank Pershad
**Last Updated**: 2026-02-19  

---

## Table of Contents

- [SQL DAO — Technical Design Document](#sql-dao--technical-design-document)
  - [Table of Contents](#table-of-contents)
  - [1. Architecture Overview](#1-architecture-overview)
    - [1.1 High-Level Architecture](#11-high-level-architecture)
    - [1.2 UML Class Diagram](#12-uml-class-diagram)
    - [1.3 Sequence Diagram — Query Execution Flow](#13-sequence-diagram--query-execution-flow)
      - [1.3.1 Write Operation (INSERT/UPDATE/DELETE)](#131-write-operation-insertupdatedelete)
      - [1.3.2 Read Operation (SELECT)](#132-read-operation-select)
      - [1.3.3 Query Failure Flow](#133-query-failure-flow)
  - [2. Layer Design](#2-layer-design)
    - [2.1 Configuration Layer](#21-configuration-layer)
    - [2.2 Driver Layer](#22-driver-layer)
    - [2.3 Connector Layer](#23-connector-layer)
    - [2.4 DAO Layer](#24-dao-layer)
    - [2.5 Application Layer](#25-application-layer)
  - [3. Logging Architecture](#3-logging-architecture)
    - [3.1 LogEvent Taxonomy](#31-logevent-taxonomy)
    - [3.2 LogBuilder Architecture](#32-logbuilder-architecture)
    - [3.3 Query Logging Security](#33-query-logging-security)
  - [4. Error Handling Architecture](#4-error-handling-architecture)
    - [4.1 Two-Tier Error Code System](#41-two-tier-error-code-system)
      - [**Tier 1: InfraErrorCode (1000-9999)**](#tier-1-infraerrorcode-1000-9999)
      - [**Tier 2: DaoErrorCode (50000-50999)**](#tier-2-daoerrorcode-50000-50999)
    - [4.2 Exception Wrapping Flow](#42-exception-wrapping-flow)
    - [4.3 Exception Hierarchy](#43-exception-hierarchy)
  - [5. Transaction Management Architecture](#5-transaction-management-architecture)
    - [5.1 Decorator-Managed Transactions](#51-decorator-managed-transactions)
      - [5.1.1 Write Path (`is_write=True`)](#511-write-path-is_writetrue)
      - [5.1.2 Read Path (`is_write=False`)](#512-read-path-is_writefalse)
    - [5.2 Manual Connection Injection](#52-manual-connection-injection)
  - [6. Design Decisions](#6-design-decisions)
    - [6.1 Single Engine per Label (not Dual-Engine)](#61-single-engine-per-label-not-dual-engine)
    - [6.2 Instance-Based Factory (not Singleton)](#62-instance-based-factory-not-singleton)
    - [6.3 Lazy Engine Initialization](#63-lazy-engine-initialization)
    - [6.4 Statement Hashing over Redaction](#64-statement-hashing-over-redaction)
    - [6.5 `?` Placeholder Conversion](#65--placeholder-conversion)
    - [6.6 READ UNCOMMITTED for All Reads](#66-read-uncommitted-for-all-reads)
    - [6.7 Two-Tier Error Codes](#67-two-tier-error-codes)
    - [6.8 Pydantic for Config Validation](#68-pydantic-for-config-validation)
    - [6.9 Context-Based Query Timing (not Instance Variable)](#69-context-based-query-timing-not-instance-variable)
    - [6.10 Defensive None Handling in Event Hooks](#610-defensive-none-handling-in-event-hooks)
    - [6.11 Per-Database Timeout for Health Checks](#611-per-database-timeout-for-health-checks)
    - [6.12 Event-Based Query Logging (not Manual)](#612-event-based-query-logging-not-manual)
    - [6.13 Decorator for Connection and Transaction Management](#613-decorator-for-connection-and-transaction-management)
    - [6.14 No Logging in DAO Layer](#614-no-logging-in-dao-layer)
  - [Appendix: Error Code Reference](#appendix-error-code-reference)
    - [InfraErrorCode (Infrastructure Errors)](#infraerrorcode-infrastructure-errors)
    - [DaoErrorCode (Query Execution Errors)](#daoerrorcode-query-execution-errors)

---

## 1. Architecture Overview

### 1.1 High-Level Architecture

The DAO library is a layered abstraction over SQLAlchemy that manages connection pools, query execution,
structured logging, and error classification. It decouples application code from raw SQLAlchemy internals
through five distinct layers.

<img src="../images/sql-dao-hld.png" alt="SQL Class Diagram" width="1000" />

**Data Flow Summary:**  
`ConfigLoader` → `DatabaseConfig` → `ConnectionFactory.register_database()` → `DatabaseConnection` →
`SQLDriver.connect()` → `Engine` → `Connection` → Database

**Usage Patterns:**

- **Direct Usage**: Services use `ConnectionFactory` directly with `@InjectConnection` decorator
- **DAO Pattern**: Services use custom DAOs (e.g., `UserDao`) that extend `BaseHelperSqlDao`
- **Configuration**: `ConfigHelper` is optional for dynamic config path resolution based on environment

---

### 1.2 UML Class Diagram

<img src="../images/sql-dao-class-diagram.png" alt="SQL Class Diagram" width="1000" />

### 1.3 Sequence Diagram — Query Execution Flow

#### 1.3.1 Write Operation (INSERT/UPDATE/DELETE)

```mermaid
sequenceDiagram
    autonumber
    participant App as Application Code
    participant Dec as @InjectConnection<br/>(is_write=True)
    participant CF as ConnectionFactory
    participant DC as DatabaseConnection
    participant Eng as Engine (Pool)
    participant QL as SQLQueryLogger
    participant DAO as BaseHelperSqlDao
    participant DB as Database

    rect rgba(40, 180, 99, 0.15)
        Note over App,DB: [BLOCK-1] Connection Acquisition
        App->>Dec: dao.create_user(username)
        Dec->>CF: get_database(label)
        CF-->>Dec: DatabaseConnection
        Dec->>DC: get_connection()
        Note over DC: Lazy init: SQLDriver.connect()<br/>if not initialized
        DC->>Eng: engine.connect()
        Eng-->>Dec: Connection
    end

    rect rgba(52, 152, 219, 0.15)
        Note over App,DB: [BLOCK-2] Transaction Begin
        Dec->>Eng: conn.begin()
        Note over Dec: Transaction scope opened
    end

    rect rgba(243, 156, 18, 0.15)
        Note over App,DB: [BLOCK-3] Query Execution
        Dec->>DAO: func(instance, conn, *args)
        DAO->>DAO: _convert_params_to_dict(query, params)
        DAO->>Eng: conn.execute(text(query), params)

        Note over QL: [TAG: EVENT-HOOK] before_cursor_execute
        Eng->>QL: before_cursor_execute(context)
        QL->>QL: context._query_start_time = perf_counter()

        Eng->>DB: Execute SQL
        DB-->>Eng: Result

        Note over QL: [TAG: EVENT-HOOK] after_cursor_execute
        Eng->>QL: after_cursor_execute(context)
        QL->>QL: duration = perf_counter() - start
        QL->>QL: hash_stmt = SHA256(statement)[:16]
        QL->>QL: LogBuilder.event(SQL_QUERY).success()<br/>.level(DEBUG).emit()

        Eng-->>DAO: CursorResult
    end

    rect rgba(52, 152, 219, 0.15)
        Note over App,DB: [BLOCK-4] Transaction Commit
        Dec->>Eng: conn.commit()
        Note over Dec: Transaction committed
    end

    rect rgba(149, 165, 166, 0.15)
        Note over App,DB: [BLOCK-5] Connection Return
        Dec->>Eng: conn.close()
        Note over Eng: Connection returned to pool
        Dec-->>App: CursorResult
    end
```

#### 1.3.2 Read Operation (SELECT)

```mermaid
sequenceDiagram
    autonumber
    participant App as Application Code
    participant Dec as @InjectConnection<br/>(is_write=False)
    participant CF as ConnectionFactory
    participant DC as DatabaseConnection
    participant Eng as Engine (Pool)
    participant QL as SQLQueryLogger
    participant DAO as BaseHelperSqlDao
    participant DB as Database

    rect rgba(40, 180, 99, 0.15)
        Note over App,DB: [BLOCK-1] Connection Acquisition
        App->>Dec: dao.get_users()
        Dec->>CF: get_database(label)
        CF-->>Dec: DatabaseConnection
        Dec->>DC: get_connection()
        DC->>Eng: engine.connect()
        Eng-->>Dec: Connection
    end

    rect rgba(230, 126, 34, 0.15)
        Note over App,DB: [BLOCK-2] Isolation & Timeout
        Dec->>Eng: conn.execution_options(<br/>isolation_level="READ UNCOMMITTED")
        Note over Dec: Dirty reads enabled (NOLOCK equivalent)
        opt query_timeout specified
            Dec->>DB: SET LOCAL statement_timeout = N<br/>(dialect-specific)
        end
    end

    rect rgba(243, 156, 18, 0.15)
        Note over App,DB: [BLOCK-3] Query Execution
        Dec->>DAO: func(instance, read_conn, *args)
        DAO->>DAO: _convert_params_to_dict(query, params)
        DAO->>Eng: conn.execute(text(query), params)

        Note over QL: [TAG: EVENT-HOOK] before_cursor_execute
        Eng->>QL: before_cursor_execute(context)
        QL->>QL: context._query_start_time = perf_counter()

        Eng->>DB: Execute SQL
        DB-->>Eng: Rows

        Note over QL: [TAG: EVENT-HOOK] after_cursor_execute
        Eng->>QL: after_cursor_execute(context)
        QL->>QL: LogBuilder.event(SQL_QUERY).success().level(DEBUG).emit()

        Eng-->>DAO: result.fetchall()
    end

    rect rgba(149, 165, 166, 0.15)
        Note over App,DB: [BLOCK-4] Connection Return
        Dec->>Eng: conn.close()
        Note over Eng: Connection returned to pool<br/>(no commit needed for reads)
        Dec-->>App: list[Row]
    end
```

#### 1.3.3 Query Failure Flow

```mermaid
sequenceDiagram
    autonumber
    participant App as Application Code
    participant DAO as BaseHelperSqlDao
    participant Eng as Engine (Pool)
    participant QL as SQLQueryLogger
    participant DB as Database

    rect rgba(231, 76, 60, 0.15)
        Note over App,DB: [BLOCK-ERR] Exception Wrapping
        DAO->>Eng: conn.execute(text(query), params)

        Note over QL: [TAG: EVENT-HOOK] before_cursor_execute
        Eng->>QL: before_cursor_execute(context)

        Eng->>DB: Execute SQL
        DB--xEng: IntegrityError (e.g., FK violation)

        Note over QL: [TAG: EVENT-HOOK] handle_error
        Eng->>QL: handle_error(exception_context)
        QL->>QL: Map to InfraErrorCode
        QL->>QL: LogBuilder.event(SQL_QUERY)<br/>.failure(error_code, exc).emit()

        Eng--xDAO: raises IntegrityError

        Note over DAO: [TAG: EXCEPTION-MAP]<br/>IntegrityError → DaoErrorCode.INTEGRITY_ERROR
        DAO->>DAO: raise SqlDaoException(<br/>DaoErrorCode.INTEGRITY_ERROR,<br/>msg, original_exc)

        DAO--xApp: SqlDaoException
        Note over App: Handle by err_code<br/>(no SQLAlchemy imports needed)
    end
```

---

## 2. Layer Design

### 2.1 Configuration Layer

**Components**: `DbConnectionEntry`, `DatabaseConfig`, `ConfigLoader`

**Responsibility**: Validate, normalize, and transport database configuration from YAML/env to driver layer.

| Component | Role | Key Behavior |
|-----------|------|-------------|
| `DbConnectionEntry` | Pydantic model carrying connection params | Pool validation (size + overflow ≤ 100), SSL conflict detection, password redaction in `__repr__`, URL-encoded `connection_string`, `safe_host_label()` for log-safe output. MSSQL: `odbc_driver` field auto-defaults to `{"driver": "ODBC Driver 18 for SQL Server"}` if not provided; allows overriding ODBC driver version. MSSQL SSL (`Encrypt`, `TrustServerCertificate`) is embedded directly in the ODBC connection string — not appended as query params. |
| `DatabaseConfig` | Wraps `DbConnectionEntry` with a label | Label format `{env}-{number}-{role}` or `{env}-{role}` validated via `Environment.normalize()` + `DatabaseRole.normalize()`. Exposes `is_primary` / `is_secondary` properties and `db_number` for multi-database support |
| `ConfigLoader` | Static factory from YAML files | Reads YAML via `ioops.YamlFileOperator`, injects passwords from external mapping (never stored in YAML), produces `list[DatabaseConfig]` |

**Validation Chain** (fail-fast):

```
YAML file → ConfigLoader.load_from_yaml()
  ├── label format validation (DatabaseConfig)
  ├── env/role normalization (Environment, DatabaseRole enums)
  ├── port range (0-65535)
  ├── pool coherence (pool_size + max_overflow ≤ 100, timeout < recycle)
  ├── SSL conflict (trust_cert ∧ ssl_verify → reject)
  ├── MSSQL: auto-inject odbc_driver default {"driver": "ODBC Driver 18 for SQL Server"} if not provided
  ├── SQLite constraints (port=0, no credentials, path required)
  └── credential presence (non-SQLite require username + password)
```

**Database Type Resolution**:

`Constants.DatabaseType` is the single source of truth mapping system names → URI schema and default port:

| System | Schema | Default Port |
|--------|--------|-------------|
| `postgresql` | `postgresql+psycopg2://` | 5432 |
| `mysql` | `mysql+pymysql://` | 3306 |
| `mssql` | `mssql+pyodbc://` | 1433 |
| `sqlite` | `sqlite:///` | 0 |

---

### 2.2 Driver Layer

**Components**: `SQLDriver`, `SQLQueryLogger`

**Responsibility**: Create a single SQLAlchemy engine, register event hooks for query logging, and validate connectivity.

**`SQLDriver` Lifecycle**:

```
SQLDriver(config, label)
    │
    ├── connect()
    │   ├── Build connection string: config.connection_string
    │   │   ├── PostgreSQL/MySQL: URI format + SSL query params (build_ssl_query_params())
    │   │   └── MSSQL: ODBC format with SSL embedded; build_ssl_query_params() returns ""
    │   ├── create_engine(uri, pool_size, max_overflow, ...)
    │   ├── Register SQLQueryLogger event listeners
    │   ├── Log SQL_INIT (DEBUG)
    │   ├── Fail-fast ping: SELECT 1
    │   ├── Log SQL_PING (INFO)
    │   ├── Log SQL_POOL_READY (INFO)
    │   └── Return Engine
    │
    └── disconnect()
        ├── engine.dispose()
        ├── Log SQL_CLOSE (INFO)
        └── Clear state (engine = None, query_logger = None)
```

**Exception Mapping in `connect()`**:

| SQLAlchemy Exception | Mapped InfraErrorCode | Trigger |
|---------------------|----------------------|---------|
| `InvalidRequestError` | `CONF_INVALID` | Bad URI or pool params |
| `OperationalError` (timeout) | `NET_TIMEOUT` | Connection timeout |
| `OperationalError` (auth) | `AUTH_FAILURE` | Bad credentials |
| `OperationalError` (other) | `NET_UNREACHABLE` | Host down |
| `DatabaseError` | `QUERY_SYNTAX` | Ping query failed |
| `SQLAlchemyError` | `UNKNOWN_FATAL` | Unexpected |

**`SQLQueryLogger` Event Hooks**:

| Hook | Event | Behavior |
|------|-------|----------|
| `before_cursor_execute` | Pre-query | Stores `time.perf_counter()` on `context._query_start_time` |
| `after_cursor_execute` | Post-query (success) | Computes duration, hashes statement with defensive None handling, detects operation, emits `SQL_QUERY` |
| `handle_error` | Post-query (failure) | Same metrics with defensive None handling, maps to `InfraErrorCode`, emits `SQL_QUERY` at ERROR |

**Note**: Statement hashing uses `(statement or "").encode()` to handle cases where SQLAlchemy passes `None`
for the statement parameter during internal operations like health check initialization.

---

### 2.3 Connector Layer

**Components**: `ConnectionFactory`, `DatabaseConnection`

**Responsibility**: Registry of labeled database connections with lazy initialization, health checks, and pool introspection.

**`ConnectionFactory`** — Instance-based registry (not singleton) for DI/test isolation:

| Method | Behavior |
|--------|----------|
| `register_database(config)` | Create `DatabaseConnection`, store by label. Rejects duplicate labels. |
| `get_database(label)` | Lookup by label. Raises `KeyError` if missing. |
| `unregister_database(label)` | Dispose engine, remove from registry. |
| `dispose_all()` | Best-effort dispose all (errors logged, never raised). |
| `health_check(timeout)` | Parallel `SELECT 1` via `ThreadPoolExecutor` with per-database timeout using `future.result(timeout=timeout)`. Status: healthy / degraded / unhealthy based on critical flag. Returns timeout-specific error messages. |
| `get_all_metrics()` | Per-label `PoolMetrics` from engine pool introspection. |
| `get_host_pool_summary(host)` | Aggregated metrics across labels sharing same DB host. |

**`DatabaseConnection`** — One engine per label with thread-safe lazy init:

- **Double-checked locking**: `_initialized` flag checked without lock (fast path),
  then re-checked under `threading.Lock` (slow path).
- **Lazy initialization**: Engine created on first `get_connection()` call, not at registration time.
- `get_connection()` → `engine.connect()` (pool checkout with `pool_pre_ping`).
- `check_health()` → `SELECT 1` with latency measurement → `HealthStatus`.
- `get_pool_metrics()` → `PoolMetrics` from `engine.pool` (checkedin, checkedout, overflow).
- `dispose()` → Idempotent under lock, sets `_initialized = False`.

---

### 2.4 DAO Layer

**Components**: `BaseHelperSqlDao`, `BaseDAOInterface`, `InjectConnection`

**Responsibility**: Execute raw SQL with automatic exception wrapping and connection/transaction lifecycle management.

**`BaseDAOInterface`** — Abstract contract defining CRUD operations:

```
read(connection, query, params) → list[Row]
insert(connection, query, params) → CursorResult
update(connection, query, params) → CursorResult
delete(connection, query, params) → CursorResult
insert_and_retrieve_data(connection, query, params) → list[Row]
```

**`BaseHelperSqlDao`** — Concrete implementation:

| Internal Method | Public Methods | Returns | Exception Mapping |
|----------------|---------------|---------|-------------------|
| `_execute_query` | `insert`, `update`, `delete` | `CursorResult` | DML-specific DaoErrorCodes |
| `_execute_and_retrieve` | `read`, `insert_and_retrieve_data` | `list[Row]` | SELECT-specific DaoErrorCodes |

**Parameter Conversion**: `?` placeholders → `:param0, :param1, ...` for SQLAlchemy `text()`.

**`InjectConnection`** — Decorator managing connection + transaction lifecycle:

| Parameter | Purpose |
|-----------|---------|
| `is_write=True` | Wraps call in `conn.begin()` / `commit()` / `rollback()` |
| `is_write=False` | Sets `READ UNCOMMITTED` isolation (dirty reads for performance) |
| `db_label` | Explicit label routing. Falls back to `DAO.default_label` if None |
| `query_timeout` | Dialect-specific timeout for reads only (`statement_timeout` for PG, `MAX_EXECUTION_TIME` for MySQL). **MSSQL**: not applied at query level — no `SET` command exists via pyodbc; timeout must be configured at ODBC/connection-string level. Raises `ValueError` if combined with `is_write=True` |

---

### 2.5 Application Layer

**Components**: Application Code, Service Classes, Optional Custom DAOs (e.g., `UserDao`)

**Responsibility**: Configure database connections, implement business logic, optionally extend
`BaseHelperSqlDao` for domain-specific query encapsulation.

**Usage Patterns**:

**Pattern 1: Direct Factory Usage** (Recommended for simple queries)

```python
# Bootstrap
configs = ConfigLoader.load_from_yaml(path, passwords)
factory = ConnectionFactory()
for config in configs:
    factory.register_database(config)

# Service layer - Direct usage
class UserService:
    def __init__(self, factory: ConnectionFactory):
        self.factory = factory

    @InjectConnection(is_write=True, db_label="prod-1-primary")
    def create_user(self, connection, username):
        connection.execute(text("INSERT INTO users (username) VALUES (:user)"), {"user": username})
```

**Pattern 2: Custom DAO Extension** (For complex domain logic)

```python
# Define custom DAO
class UserDao(BaseHelperSqlDao):
    def __init__(self, factory: ConnectionFactory):
        super().__init__(factory, default_label="prod-1-primary")

    @InjectConnection(is_write=True)
    def create_user(self, connection, username):
        return self.insert(connection, "INSERT INTO users (username) VALUES (?)", [username])

    @InjectConnection(is_write=False)
    def get_users(self, connection):
        return self.read(connection, "SELECT * FROM users", [])

# Service layer - Uses DAO
class UserService:
    def __init__(self, dao: UserDao):
        self.dao = dao

    def create_user(self, username):
        return self.dao.create_user(username)
```

**Typical Application Bootstrap**:

```python
# 1. Optional: Config path helper
helper = ConfigHelper(env="DEVELOPMENT")  # Resolves config/{env}.yaml

# 2. Load database configurations
configs = ConfigLoader.load_from_yaml(
    config_path=helper.config_path,
    passwords={"dev-1-primary": os.getenv("DB_PASSWORD")}
)

# 3. Initialize factory
factory = ConnectionFactory()

# 4. Register all databases
for config in configs:
    factory.register_database(config)

# 5. Health check (optional)
health_status = factory.health_check()

# 6. Initialize services/DAOs
user_dao = UserDao(factory)  # If using DAO pattern
user_service = UserService(user_dao)  # Or UserService(factory) for direct usage

# 7. Execute business logic
user_service.create_user("john_doe")
```

---

## 3. Logging Architecture

### 3.1 LogEvent Taxonomy

All SQL operations emit structured logs using the LogEvent taxonomy:

| Event | When | Level | Fields |
|-------|------|-------|--------|
| `SQL_INIT` | Connector initialization | INFO | db.dialect, db.host, db.name, db.pool.* |
| `SQL_PING` | Connection validation | INFO/ERROR | db.host, duration_ms, error.code |
| `SQL_POOL_READY` | Pool created successfully | INFO | db.pool.size, db.pool.max_overflow |
| `SQL_QUERY` | Query execution | DEBUG/ERROR | db.operation, db.statement.hash, duration_ms, param_count |
| `SQL_CLOSE` | Engine disposal | INFO | - |

### 3.2 LogBuilder Architecture

**Purpose**: Fluent API for structured logging with LogEvent taxonomy.

**Interface**:

```python
class LogBuilder:
    def __init__(logger: Logger)

    def event(event: LogEvent) -> LogBuilder
    def success() -> LogBuilder
    def failure(error_code: Union[InfraErrorCode, DaoErrorCode], exc: Exception) -> LogBuilder
    def field(key: str, value: Any) -> LogBuilder
    def msg(message: str) -> LogBuilder
    def emit() -> None
```

### 3.3 Query Logging Security

**Statement Hashing**:

- SQL statements are hashed (SHA-256) before logging
- Prevents sensitive data in WHERE clauses from appearing in logs
- Only first 16 characters of hash logged for readability

**Parameter Safety**:

- Only parameter **count** is logged, never values
- Prevents PII, credentials, or sensitive data leakage
- Sufficient for query pattern analysis

**Thread Safety**:

- Uses `context._query_start_time` attribute (not class variable)
- Prevents race conditions in concurrent query execution
- Each query execution has isolated timing context

---

## 4. Error Handling Architecture

### 4.1 Two-Tier Error Code System

**Design Rationale**: Separate infrastructure failures from application-level query errors.

#### **Tier 1: InfraErrorCode (1000-9999)**

Infrastructure-level errors from Driver/Connector layer.

| Range | Category | Examples | Usage |
|-------|----------|----------|-------|
| 1000-1999 | Configuration | CONF_INVALID, CONF_SSL_ERROR | Driver initialization |
| 2000-2999 | Network | NET_TIMEOUT, NET_UNREACHABLE | Connection failures |
| 3000-3999 | Authentication | AUTH_FAILURE, AUTH_FORBIDDEN | Credential errors |
| 4000-4999 | Schema/ODM | QUERY_SYNTAX, DATA_VALIDATION | Schema issues |
| 9000+ | Unknown | UNKNOWN_FATAL | Unexpected errors |

**Used By**: `SQLDriver.connect()`, `DatabaseConnection._initialize()`  
**Logged By**: `SQLQueryLogger` (in `SQL_INIT`, `SQL_PING` events)

#### **Tier 2: DaoErrorCode (50000-50999)**

Query execution errors from DAO layer.

| Range | Category | Examples | Usage |
|-------|----------|----------|-------|
| 50090-50099 | Integrity | INTEGRITY_ERROR, INTEGRITY_SELECT | Constraint violations |
| 50100-50199 | Operational | OPERATIONAL_ERROR, OPERATIONAL_SELECT | Connection/deadlock |
| 50200-50299 | Data | DATA_ERROR, DATA_SELECT | Type mismatches |
| 50300-50399 | Programming | PROGRAMMING_ERROR, PROGRAMMING_SELECT | SQL syntax errors |
| 50400-50499 | SQLAlchemy | SQLALCHEMY_ERROR | Generic SQLAlchemy |
| 50900-50999 | Unknown | UNKNOWN_ERROR | Unexpected errors |

**Used By**: `BaseHelperSqlDao._execute_query()`, `BaseHelperSqlDao._execute_and_retrieve()`  
**Wraps**: SQLAlchemy exceptions (`IntegrityError`, `OperationalError`, etc.)

### 4.2 Exception Wrapping Flow

```
SQLAlchemy Exception (e.g., IntegrityError)
    ↓
BaseSqlDao._execute_query() catches it
    ↓
Wraps in SqlDaoException(DaoErrorCode.INTEGRITY_ERROR, msg, original_exc)
    ↓
SQLQueryLogger already logged query failure with InfraErrorCode
    ↓
Application catches SqlDaoException
    ↓
Application handles based on err_code (no SQLAlchemy knowledge needed)
```

**Why Wrapping?**

- **Database Agnostic**: Application code never imports SQLAlchemy
- **Stable API**: Error codes don't change with SQLAlchemy upgrades
- **Programmatic Handling**: Applications can handle errors by code, not exception type
- **Observability**: Error codes enable dashboard metrics and alerting

### 4.3 Exception Hierarchy

```python
DaoException (base)
├── MongoConnectionException (InfraErrorCode: NET_*, AUTH_*)
├── MongoODMException (InfraErrorCode: ODM_*, DATA_*)
└── SqlDaoException (InfraErrorCode OR DaoErrorCode)
    ├── Driver layer: SqlDaoException(InfraErrorCode.NET_TIMEOUT, ...)
    └── DAO layer: SqlDaoException(DaoErrorCode.INTEGRITY_ERROR, ...)
```

---

## 5. Transaction Management Architecture

### 5.1 Decorator-Managed Transactions

The `@InjectConnection` decorator handles the full connection + transaction lifecycle automatically.

#### 5.1.1 Write Path (`is_write=True`)

```mermaid
sequenceDiagram
    autonumber
    participant App as Application
    participant Dec as @InjectConnection
    participant CF as ConnectionFactory
    participant Eng as Engine
    participant DB as Database

    rect rgba(40, 180, 99, 0.15)
        Note over App,DB: [BLOCK-ACQUIRE] Connection Checkout
        App->>Dec: dao.create_user(username)
        Dec->>CF: get_database(label)
        Dec->>Eng: engine.connect()
        Eng-->>Dec: Connection
    end

    rect rgba(52, 152, 219, 0.15)
        Note over App,DB: [BLOCK-TXN] Transaction Scope
        Dec->>Eng: conn.begin()
        Dec->>App: func(instance, conn, *args)
        App->>Eng: conn.execute(INSERT ...)
        Eng->>DB: Execute
        DB-->>Eng: OK
        Eng-->>App: CursorResult
    end

    alt Success
        rect rgba(40, 180, 99, 0.2)
            Note over Dec,DB: [TAG: COMMIT]
            Dec->>Eng: conn.commit()
        end
    else Exception raised
        rect rgba(231, 76, 60, 0.2)
            Note over Dec,DB: [TAG: ROLLBACK]
            Dec->>Eng: conn.rollback()
            Dec--xApp: SqlDaoException
        end
    end

    rect rgba(149, 165, 166, 0.15)
        Note over App,DB: [BLOCK-RETURN] Connection Return
        Dec->>Eng: conn.close()
        Note over Eng: Returned to pool
    end
```

**Key Behavior**:

- `conn.begin()` opens an explicit transaction
- On success: automatic `commit()` via context manager
- On exception: automatic `rollback()` via context manager
- `conn.close()` always executes (returns to pool)

#### 5.1.2 Read Path (`is_write=False`)

```mermaid
sequenceDiagram
    autonumber
    participant App as Application
    participant Dec as @InjectConnection
    participant CF as ConnectionFactory
    participant Eng as Engine
    participant DB as Database

    rect rgba(40, 180, 99, 0.15)
        Note over App,DB: [BLOCK-ACQUIRE] Connection Checkout
        App->>Dec: dao.get_users()
        Dec->>CF: get_database(label)
        Dec->>Eng: engine.connect()
        Eng-->>Dec: Connection
    end

    rect rgba(230, 126, 34, 0.15)
        Note over App,DB: [BLOCK-ISOLATION] Dirty Read Setup
        Dec->>Eng: conn.execution_options(<br/>isolation_level="READ UNCOMMITTED")
        Note over Dec: [TAG: NOLOCK] Prevents shared locks
    end

    opt query_timeout specified
        rect rgba(241, 196, 15, 0.15)
            Note over Dec,DB: [BLOCK-TIMEOUT] Dialect-Specific Timeout
            alt PostgreSQL
                Dec->>DB: SET LOCAL statement_timeout = N ms
            else MySQL
                Dec->>DB: SET SESSION MAX_EXECUTION_TIME = N ms
            else MSSQL
                Note over Dec: Engine-level connect_args timeout
            end
        end
    end

    rect rgba(243, 156, 18, 0.15)
        Note over App,DB: [BLOCK-QUERY] Query Execution
        Dec->>App: func(instance, read_conn, *args)
        App->>Eng: conn.execute(SELECT ...)
        Eng->>DB: Execute
        DB-->>Eng: Rows
        Eng-->>App: list[Row]
    end

    rect rgba(149, 165, 166, 0.15)
        Note over App,DB: [BLOCK-RETURN] Connection Return
        Dec->>Eng: conn.close()
        Note over Eng: No commit needed
    end
```

**Key Behavior**:

- No explicit transaction (autocommit-like for reads)
- `READ UNCOMMITTED` isolation level for dirty reads (NOLOCK equivalent)
- Optional per-query timeout (dialect-specific SQL commands)
- `query_timeout` validation: raises `ValueError` if combined with `is_write=True`

---

### 5.2 Manual Connection Injection

For testing or advanced scenarios, connections can be injected directly, bypassing the decorator.

```mermaid
sequenceDiagram
    autonumber
    participant Test as Test / Caller
    participant DAO as BaseHelperSqlDao
    participant Eng as Engine
    participant DB as Database

    rect rgba(155, 89, 182, 0.15)
        Note over Test,DB: [BLOCK-MANUAL] Caller-Managed Connection
        Test->>Eng: engine.connect()
        Eng-->>Test: Connection

        Note over Test: [TAG: BYPASS] First arg is Connection<br/>→ decorator skips factory lookup

        Test->>DAO: dao.create_user(connection, username)
        Note over DAO: @InjectConnection detects<br/>isinstance(args[0], Connection) → pass-through
        DAO->>Eng: conn.execute(INSERT ...)
        Eng->>DB: Execute
        DB-->>Eng: OK
        Eng-->>DAO: CursorResult
        DAO-->>Test: CursorResult
    end

    rect rgba(149, 165, 166, 0.15)
        Note over Test,DB: [BLOCK-CLEANUP] Caller Manages Lifecycle
        Test->>Eng: conn.commit() or conn.rollback()
        Test->>Eng: conn.close()
        Note over Test: Full control over<br/>transaction boundaries
    end
```

**Detection Logic** (in `@InjectConnection.__call__`):

```python
if args and isinstance(args[0], Connection):
    return func(instance, *args, **kwargs)  # Pass-through, no factory lookup
```

**Use Cases**:

- **Unit tests**: Inject a transactional connection, rollback after each test
- **Batch operations**: Share a single transaction across multiple DAO calls
- **Migration scripts**: Caller provides connection with specific isolation level

---

## 6. Design Decisions

### 6.1 Single Engine per Label (not Dual-Engine)

**Decision**: Each `DatabaseConnection` holds one engine. Primary vs. secondary is a label concern, not an engine concern.

**Rationale**: Simplifies `SQLDriver` (no dual-engine complexity). Role routing is handled at
`ConnectionFactory` level via label conventions (`prod-1-primary`, `prod-1-secondary`). Applications register
two separate configs for R/W and R/O if needed.

---

### 6.2 Instance-Based Factory (not Singleton)

**Decision**: `ConnectionFactory` is an instance, not a module-level singleton.

**Rationale**: Enables clean dependency injection, test isolation (each test gets its own factory), and
prevents hidden global state. Multiple factories can coexist (e.g., multi-tenant services).

---

### 6.3 Lazy Engine Initialization

**Decision**: Engine is not created at `register_database()` time but on first `get_connection()`.

**Rationale**: Avoids blocking application startup if a non-critical DB is temporarily unavailable.
Combined with double-checked locking for thread safety.

---

### 6.4 Statement Hashing over Redaction

**Decision**: SQL statements are SHA-256 hashed (first 16 chars) instead of pattern-redacted.

**Rationale**: Regex-based redaction is fragile (misses novel patterns, breaks on complex SQL). Hashing is
deterministic—same query always produces same hash—enabling pattern correlation in dashboards without any
risk of PII leakage.

---

### 6.5 `?` Placeholder Conversion

**Decision**: DAO methods accept `?` positional placeholders, internally converted to `:param0, :param1, ...`.

**Rationale**: `?` is the most familiar placeholder syntax across languages/ORMs. SQLAlchemy `text()`
requires named parameters. The conversion is transparent to callers.

---

### 6.6 READ UNCOMMITTED for All Reads

**Decision**: All `is_write=False` queries run at `READ UNCOMMITTED` isolation level.

**Rationale**: Prevents shared locks on read-heavy workloads (equivalent to SQL Server `NOLOCK`).
Acceptable trade-off: dirty reads are tolerable for analytics, dashboards, and most read paths. Write
operations use the engine's default isolation level (typically `READ COMMITTED`).

---

### 6.7 Two-Tier Error Codes

**Decision**: Separate `InfraErrorCode` (1000-9999) from `DaoErrorCode` (50000-50999).

**Rationale**: Infrastructure failures (network, auth, config) are fundamentally different from query
execution failures (constraint violations, syntax errors). Separate ranges enable distinct alerting rules
and dashboard panels. The non-overlapping numeric ranges allow a single `err_code` field in exceptions.

---

### 6.8 Pydantic for Config Validation

**Decision**: `DbConnectionEntry` and `DatabaseConfig` use Pydantic `BaseModel`.

**Rationale**: Declarative validation (field types, ranges, cross-field validators) catches
misconfigurations at load time rather than at first query. `model_validator` enforces pool coherence
(size + overflow ≤ 100) and SSL conflict detection (trust_cert ∧ ssl_verify → reject).

---

### 6.9 Context-Based Query Timing (not Instance Variable)

**Decision**: Query start time stored on `context._query_start_time`, not `self.query_start_time`.

**Rationale**: Instance variables are shared across concurrent queries, causing race conditions.
SQLAlchemy's `ExecutionContext` is per-query, making it the correct scope for timing data.

---

### 6.10 Defensive None Handling in Event Hooks

**Decision**: SQLQueryLogger event hooks use `(statement or "").encode()` instead of `statement.encode()`.

**Rationale**: SQLAlchemy event hooks can receive `None` for the statement parameter during internal operations
(e.g., health check engine initialization). While normal query execution always provides statement strings,
defensive None handling prevents `'NoneType' object has no attribute 'encode'` errors during edge cases.
This pattern ensures robustness without impacting normal query logging.

---

### 6.11 Per-Database Timeout for Health Checks

**Decision**: Health checks apply timeout per database using `future.result(timeout=timeout)`,
not globally via `as_completed(futures, timeout=timeout)`.

**Rationale**: Global timeout would fail entire health check batch if any single slow database exceeds the limit.
Per-database timeout allows independent timeout handling—each database gets full timeout duration,
and slow databases are marked unhealthy individually without affecting others.
Provides more granular error reporting with timeout-specific messages.

---

### 6.12 Event-Based Query Logging (not Manual)

**Decision**: Query logging is handled by `SQLQueryLogger` via SQLAlchemy event hooks,
not by explicit logging calls inside DAO methods.

**Rationale**: Manual logging in each DAO method duplicates code and is error-prone — developers
can forget to log, use inconsistent fields, or double-log. The SQLAlchemy event system
(`before_cursor_execute`, `after_cursor_execute`, `handle_error`) fires automatically for every
query regardless of which DAO method executes it.

**Benefits**:

- Zero application code changes — any query executed through the engine is logged
- Automatic coverage for all queries including health checks and pings
- Thread-safe timing via `ExecutionContext` (see §6.9)
- Consistent log structure across all operations and dialects

---

### 6.13 Decorator for Connection and Transaction Management

**Decision**: Connection acquisition and transaction lifecycle are handled by the
`@InjectConnection` decorator, not inline in DAO methods.

**Rationale**: Without the decorator, every DAO method would repeat the same boilerplate: get
connection from factory, begin transaction, commit or rollback on exception, close connection.
This is mechanical, repetitive, and easy to get wrong (e.g. forgetting rollback on a specific
exception path).

**Benefits**:

- DAO methods contain only business logic (query + params)
- Consistent transaction handling — impossible to forget commit, rollback, or connection return
- Single place to change connection or transaction behaviour across all DAOs
- Manual injection bypass (`isinstance(args[0], Connection)`) preserves testability without sacrificing the pattern

---

### 6.14 No Logging in DAO Layer

**Decision**: `BaseHelperSqlDao` and its subclasses contain no logging calls.

**Rationale**: `SQLQueryLogger` event hooks (§6.12) already log every query with full context —
operation type, duration, statement hash, parameter count, and error code. Adding logging in the
DAO layer would produce duplicate, inconsistent log entries for the same query execution and force
DAO authors to manually maintain log field consistency.

**Principle**: Each query execution emits exactly one structured log entry, owned by the driver layer.

---

## Appendix: Error Code Reference

### InfraErrorCode (Infrastructure Errors)

| Code | Name | Layer | Meaning |
|------|------|-------|---------|
| 1001 | CONF_INVALID | Driver | Invalid configuration parameter |
| 1002 | CONF_MISSING_CREDS | Driver | Username/password missing |
| 1003 | CONF_SSL_ERROR | Driver | SSL/TLS certificate error |
| 1004 | CONF_POOL_INVALID | Driver | Pool parameter validation failed |
| 2001 | NET_UNREACHABLE | Driver | Host unreachable |
| 2002 | NET_TIMEOUT | Driver | Connection timeout |
| 2003 | NET_DNS_FAILURE | Driver | SRV/DNS lookup failed |
| 2004 | NET_CONN_REFUSED | Driver | Port closed / connection refused |
| 2005 | NET_HANDSHAKE_FAIL | Driver | Protocol/TLS handshake failure |
| 3001 | AUTH_FAILURE | Driver | Authentication failed |
| 3002 | AUTH_FORBIDDEN | Driver | Authorized but access denied |
| 4001 | ODM_INIT_FAIL | Driver | Model registry initialization failed |
| 4002 | QUERY_SYNTAX | Driver | SQL syntax error during ping |
| 4003 | DATA_VALIDATION | Driver | Schema validation failed |
| 9999 | UNKNOWN_FATAL | Driver | Unexpected fatal error |

### DaoErrorCode (Query Execution Errors)

| Code | Name | Layer | Meaning |
|------|------|-------|---------|
| 50090 | INTEGRITY_ERROR | DAO | Constraint violation (FK, unique, etc.) |
| 50091 | OPERATIONAL_ERROR | DAO | Database operational error |
| 50092 | DATA_ERROR | DAO | Type mismatch, value out of range |
| 50093 | PROGRAMMING_ERROR | DAO | SQL syntax error, table not found |
| 50094 | SQLALCHEMY_ERROR | DAO | Generic SQLAlchemy error |
| 50095 | INTEGRITY_SELECT | DAO | Integrity error during SELECT |
| 50096 | OPERATIONAL_SELECT | DAO | Operational error during SELECT |
| 50097 | DATA_SELECT | DAO | Data error during SELECT |
| 50098 | PROGRAMMING_SELECT | DAO | Programming error during SELECT |
| 50099 | UNKNOWN_ERROR | DAO | Unexpected error |
