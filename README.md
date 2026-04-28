
# DAO SDK - Database Access Library

**Version:** 2.0.0  
**Status:** Production Ready  
**Last Updated:** January 2026

---

## Overview

DAO SDK is a comprehensive database access library that simplifies database operations across SQL and NoSQL
platforms. Built on SQLAlchemy for relational databases and Motor/Beanie for MongoDB, it provides
enterprise-grade connection management, intelligent query handling, and robust operational
monitoring—all through a clean, intuitive interface.

**Supported Databases**:

- **SQL (Synchronous)**: PostgreSQL, MySQL, Microsoft SQL Server, SQLite
- **NoSQL (Asynchronous)**: MongoDB (replica sets and sharded clusters)

---

## Current Capabilities

### Multi-Database Support

Connect to multiple databases simultaneously with flexible configuration:

- **Primary and replica routing** — Direct SQL queries to appropriate databases based on workload
- **Multiple SQL platforms** — PostgreSQL, MySQL, Microsoft SQL Server, SQLite
- **MongoDB support** — Async Motor client with Beanie ODM and replica set awareness
- **Environment-based configuration** — Manage connections across development, staging, and production
- **Dynamic connection pooling** — Automatic resource management with health monitoring

#### Connection Pooling Architecture

```mermaid
%%{init: {'theme':'base', 'themeVariables': { 'primaryColor':'#2d3748','primaryTextColor':'#e2e8f0','primaryBorderColor':'#4a5568','lineColor':'#ffffff','secondaryColor':'#2c5282','tertiaryColor':'#2f855a','background':'#1a202c','mainBkg':'#2d3748','secondaryBkg':'#2c5282','tertiaryBkg':'#2f855a'}}}%%
graph TB
    subgraph Application["Application Layer"]
        DAO1[User DAO]
        DAO2[Report DAO]
        DAO3[Analytics DAO]
    end

    subgraph Factory["ConnectionFactory"]
        CF[Connection Registry]
    end

    subgraph Primary["Primary Database-prod-primary"]
        PP["Connection Pool<br/>Size: 10 + Overflow: 5"]
        PC1[("Active Connection")]
        PC2[("Active Connection")]
        PC3[("Idle Connection")]
        PP --> PC1
        PP --> PC2
        PP --> PC3
    end

    subgraph Replica["Read Replica-prod-replica"]
        RP["Connection Pool<br/>Size: 20 + Overflow: 10"]
        RC1[("Active Connection")]
        RC2[("Active Connection")]
        RC3[("Idle Connection")]
        RC4[("Idle Connection")]
        RP --> RC1
        RP --> RC2
        RP --> RC3
        RP --> RC4
    end

    subgraph Database["Database Servers"]
        DB1[("PostgreSQL<br/>Primary<br/>Read/Write")]
        DB2[("PostgreSQL<br/>Replica<br/>Read-Only")]
    end

    DAO1 -->|"@InjectConnection<br/>is_write=True"| CF
    DAO2 -->|"@InjectConnection<br/>is_write=False"| CF
    DAO3 -->|"@InjectConnection<br/>query_timeout=300"| CF

    CF -->|Write Operations| PP
    CF -->|Read Operations| RP

    PC1 -.->|SQL Query| DB1
    PC2 -.->|SQL Query| DB1
    RC1 -.->|SQL Query| DB2
    RC2 -.->|SQL Query| DB2

    style DAO1 fill:#4a90e2,stroke:#357abd,color:#fff
    style DAO2 fill:#4a90e2,stroke:#357abd,color:#fff
    style DAO3 fill:#4a90e2,stroke:#357abd,color:#fff
    style CF fill:#f39c12,stroke:#d68910,color:#fff
    style PP fill:#e74c3c,stroke:#c0392b,color:#fff
    style RP fill:#27ae60,stroke:#229954,color:#fff
    style PC1 fill:#ec7063,stroke:#cb4335,color:#fff
    style PC2 fill:#ec7063,stroke:#cb4335,color:#fff
    style PC3 fill:#aab7b8,stroke:#808b96,color:#fff
    style RC1 fill:#52be80,stroke:#28b463,color:#fff
    style RC2 fill:#52be80,stroke:#28b463,color:#fff
    style RC3 fill:#aab7b8,stroke:#808b96,color:#fff
    style RC4 fill:#aab7b8,stroke:#808b96,color:#fff
    style DB1 fill:#336791,stroke:#2d5a7b,color:#fff
    style DB2 fill:#5dade2,stroke:#3498db,color:#fff
    style Application fill:#2c3e50,stroke:#34495e,color:#e2e8f0
    style Factory fill:#5a4a2a,stroke:#6a5a3a,color:#e2e8f0
    style Primary fill:#5a3a3a,stroke:#6a4a4a,color:#e2e8f0
    style Replica fill:#3a5a3a,stroke:#4a6a4a,color:#e2e8f0
    style Database fill:#4a3a5a,stroke:#5a4a6a,color:#e2e8f0
```

#### Supported Database Platforms

```mermaid
%%{init: {'theme':'base', 'themeVariables': { 'primaryColor':'#2d3748','primaryTextColor':'#e2e8f0','primaryBorderColor':'#4a5568','lineColor':'#ffffff','secondaryColor':'#2c5282','tertiaryColor':'#2f855a'}}}%%
graph TB
    subgraph DAO["DAO SDK v2.0"]
        Core[SQLAlchemy Core]
    end

    subgraph SQL["Relational Databases"]
        PG[("PostgreSQL<br/>psycopg2")]
        MY[("MySQL<br/>pymysql")]
        MS[("SQL Server<br/>pyodbc")]
        SQ[("SQLite<br/>sqlite3")]
    end

    subgraph NoSQL["NoSQL Databases"]
        MG[("MongoDB<br/>Motor + Beanie")]
    end

    Core -->|Production Ready| PG
    Core -->|Production Ready| MY
    Core -->|Production Ready| MS
    Core -->|Production Ready| SQ
    Core -->|Production Ready| MG

    style PG fill:#336791,stroke:#2d5a7b,color:#fff
    style MY fill:#00758f,stroke:#005a6f,color:#fff
    style MS fill:#cc2927,stroke:#a32020,color:#fff
    style SQ fill:#003b57,stroke:#002a3d,color:#fff
    style MG fill:#47a248,stroke:#388e3c,color:#fff
    style Core fill:#4a90e2,stroke:#357abd,color:#fff
    style DAO fill:#2c3e50,stroke:#34495e,color:#e2e8f0
    style SQL fill:#2d4a5a,stroke:#3a5a6a,color:#e2e8f0
    style NoSQL fill:#2a4a2a,stroke:#3a5a3a,color:#e2e8f0
```

### NoSQL Document Operations

Async-first MongoDB integration built on Motor and Beanie:

- **Beanie ODM** — Type-safe document operations with automatic Pydantic validation
- **Singleton connector** — One Motor client per application with global ODM binding
- **Topology awareness** — Replica set and sharded cluster support with automatic failover
- **Connection pooling** — Configurable min/max pool sizes with server selection timeout
- **Fail-fast initialization** — Ping validation on startup before committing connection state

### Intelligent Query Management

Built-in protections for production workloads:

- **Query timeout protection** (180-second default) — Prevents long-running queries from exhausting resources
- **Lock-free reads** — READ UNCOMMITTED isolation for large table queries without blocking writes
- **Automatic transaction handling** — Write operations wrapped in transactions, reads optimized for performance
- **Connection injection** — Clean separation between business logic and connection management

### Configuration & Validation

Safe, validated database configurations:

- **YAML-based configuration** — Human-readable SQL connection settings per environment
- **Programmatic NoSQL config** — `NoSQLConnectionEntry` constructed in `read_and_load_config()` (env vars, Vault, etc.)
- **Automatic validation** — Port ranges, pool size limits, and timeout coherence checks
- **Password security** — Automatic redaction in logs and error messages
- **SSL/TLS support** — Encrypted connections with custom certificate handling

### Operational Excellence

Production-ready monitoring and diagnostics:

- **Health checks** — Per-database health status with latency tracking (SQL), ping-based startup validation (NoSQL)
- **Query logging** — Automatic SQL timing via event hooks; MongoDB infrastructure lifecycle events
- **Pool metrics** — Real-time SQL pool visibility (checked-out, checked-in, overflow)
- **Structured error handling** — Stable numeric error codes for faster diagnosis and resolution

### Developer Experience

Designed for productivity:

- **Decorator-based SQL API** — `@InjectConnection` handles connection checkout, transactions, and isolation
- **Beanie active record** — NoSQL document models carry their own operations; no connection injection needed
- **Pandas integration** — Direct SQL query results to DataFrames for analysis
- **Type safety** — Pydantic-validated SQL configs and Beanie document schemas catch errors early
- **Testing support** — Manual connection injection for isolated SQL unit tests

---

## Architecture Overview

### SQL

Five-layer stack with explicit connection management:

- **Configuration Layer**: `DbConnectionEntry` (Pydantic) with pool, SSL/TLS, and timeout validation
- **Driver Layer**: `SQLDriver` creates the SQLAlchemy engine; `SQLQueryLogger` hooks `before/after_cursor_execute`
- **Connector Layer**: `ConnectionFactory` instance registry with labeled `DatabaseConnection` objects and lazy engine init
- **DAO Layer**: `BaseHelperSqlDao` with `@InjectConnection` decorator for transaction and isolation management
- **Error Handling**: Two-tier codes — `InfraErrorCode` (driver/connector) + `DaoErrorCode` (query execution)

> 📖 [SQL DAO Design](docs/SQL/SQL-DAO-DESIGN.md) · [SQL API Reference](docs/SQL/API-REFERENCE.md)

### NoSQL

Three-layer stack — Beanie replaces the DAO layer:

- **Configuration Layer**: `NoSQLConnectionEntry` (dataclass) with pool, SRV, and SSL settings
- **Driver Layer**: `MongoDriver` creates the `AsyncIOMotorClient`; optional `QueryLogger` via PyMongo `CommandListener`
- **Connector Layer**: `MongoConnector` class-level singleton with two-phase `init()` — connectivity then Beanie ODM binding
- **ODM Layer**: Beanie `Document` models (active record — model = data + operations, no DAO wrapper needed)
- **Error Handling**: Single-tier codes — `InfraErrorCode` only (Beanie exceptions are not wrapped)

> 📖 [NoSQL DAO Design](docs/NOSQL/NOSQL-DAO-DESIGN.md) · [NoSQL API Reference](docs/NOSQL/API-REFERENCE.md)

---

## Design Principles

### 1. Separation of Concerns

Each layer has a single responsibility — configuration, driver creation, lifecycle
management, and query execution are never mixed.

### 2. Singleton Connectors

- **SQL**: `ConnectionFactory` is instance-based, supporting multiple labeled databases and test isolation
- **NoSQL**: `MongoConnector` is a class-level singleton — one Motor client per process, enforced by `__new__`

### 3. Fail-Fast Validation

- SQL: `SELECT 1` ping on first engine connection
- NoSQL: `admin.command("ping")` before committing client state in `init()`
- Both raise typed exceptions at startup so misconfiguration is never silent

### 4. Stable Error Codes

SQLAlchemy and PyMongo exceptions are wrapped into stable numeric codes.
Applications handle errors by code, not by catching driver-specific exception types.

### 5. Automatic Logging

- SQL: Query timing and operation type captured automatically via SQLAlchemy event hooks — zero application code changes
- NoSQL: Structured `MONGO_INIT`, `MONGO_PING`, `MONGO_ODM_INIT`, and `MONGO_CLOSE` events at lifecycle boundaries
- Statement hashing (SHA-256) and credential redaction prevent sensitive data in logs

---

## Future Roadmap

### Phase 3: Advanced Query Optimization

- **Query debouncing** — Automatic deduplication of identical concurrent queries to reduce database load

---

## Quick Start

### SQL Quick Start

```python
from daolib import ConnectionFactory, ConfigLoader, InjectConnection, BaseHelperSqlDao

# 1. Load configuration
configs = ConfigLoader.load_from_yaml("config/production.yaml")

# 2. Initialize factory
factory = ConnectionFactory()
for config in configs:
    factory.register_database(config)

# 3. Use in your DAO
class UserDao(BaseHelperSqlDao):
    def __init__(self, factory):
        super().__init__(factory, default_label="prod-primary")

    @InjectConnection(is_write=False, query_timeout=60)
    def get_user_by_id(self, connection, user_id: int):
        return self.read(
            connection,
            "SELECT * FROM users WHERE id = ?",
            [user_id]
        )

    @InjectConnection(is_write=True)
    def create_user(self, connection, username: str, email: str):
        return self.insert(
            connection,
            "INSERT INTO users (username, email) VALUES (?, ?)",
            [username, email]
        )

# 4. Use your DAO
user_dao = UserDao(factory)
user = user_dao.get_user_by_id(123)
```

### NoSQL Quick Start

```python
from daolib.drivers.nosql.config import NoSQLConnectionEntry
from daolib.drivers.nosql.mongo_connector import MongoConnector

# 1. Define your connector — implement read_and_load_config() for your config source
class AppMongoConnector(MongoConnector):
    def read_and_load_config(self) -> NoSQLConnectionEntry:
        return NoSQLConnectionEntry(
            username=os.getenv("MONGO_USER"),
            password=os.getenv("MONGO_PASS"),
            host=os.getenv("MONGO_HOST"),
            database=os.getenv("MONGO_DB"),
            use_srv=True,
        )

    @property
    def database_name(self) -> str:
        return os.getenv("MONGO_DB")

# 2. Define your document model — model IS the DAO (active record)
class User(Document):
    username: str
    email: str

    class Settings:
        name = "users"

    @classmethod
    async def find_by_email(cls, email: str):
        return await cls.find_one(cls.email == email)

# 3. Initialize at startup (e.g., FastAPI lifespan)
connector = AppMongoConnector(document_models=[User])
await connector.init()

# 4. Use directly — no connection injection needed
user = await User(username="john", email="john@example.com").insert()
found = await User.find_by_email("john@example.com")
```

---

## Configuration Example

### SQL Configuration (YAML)

```yaml
databases:
  prod-primary:
    system: postgresql
    host: db.company.com
    port: 5432
    database: analytics
    username: app_writer
    pool_size: 10
    max_overflow: 5
    query_timeout: 180  # 3 minutes for large queries

  prod-replica:
    system: postgresql
    host: db-replica.company.com
    port: 5432
    database: analytics
    username: app_reader
    pool_size: 20
    max_overflow: 10
    query_timeout: 300  # 5 minutes for reporting queries
```

### NoSQL Configuration (Programmatic)

```python
NoSQLConnectionEntry(
    username=os.getenv("MONGO_USER"),
    password=os.getenv("MONGO_PASS"),
    host=os.getenv("MONGO_HOST"),       # e.g. cluster.mongodb.net for Atlas
    database=os.getenv("MONGO_DB"),
    min_pool_size=10,
    max_pool_size=50,
    server_selection_timeout_ms=5000,
    use_srv=True,   # mongodb+srv:// scheme for Atlas
    use_ssl=True,
)
```

---

## Error Handling

### Error Code Taxonomy

| Range | Tier | Category | Used By |
|-------|------|----------|---------|
| 1000–1999 | `InfraErrorCode` | Configuration | SQL + NoSQL drivers |
| 2000–2999 | `InfraErrorCode` | Network | SQL + NoSQL drivers |
| 3000–3999 | `InfraErrorCode` | Authentication | SQL + NoSQL drivers |
| 4000–4999 | `InfraErrorCode` | ODM | NoSQL connector only |
| 50000–50999 | `DaoErrorCode` | Query Execution | SQL DAO layer only |

### Exception Classes

```python
from daolib.exceptions import SqlDaoException, MongoConnectionException, MongoODMException
from daolib.constants import InfraErrorCode, DaoErrorCode

# SQL query errors
except SqlDaoException as e:
    if e.err_code == DaoErrorCode.INTEGRITY_ERROR:
        # handle duplicate key / FK violation

# MongoDB connection errors
except MongoConnectionException as e:
    if e.err_code == InfraErrorCode.NET_TIMEOUT:
        # handle timeout
    elif e.err_code == InfraErrorCode.AUTH_FAILURE:
        # handle bad credentials

# MongoDB ODM errors
except MongoODMException as e:
    if e.err_code == InfraErrorCode.ODM_INIT_FAIL:
        # handle Beanie initialization failure
```

---

## SQL vs NoSQL Comparison

| Aspect | SQL | NoSQL |
|--------|-----|-------|
| **Execution Model** | Synchronous | Asynchronous |
| **Driver** | SQLAlchemy | Motor (`AsyncIOMotorClient`) |
| **Data Layer** | `BaseHelperSqlDao` + `@InjectConnection` | Beanie `Document` models |
| **Transaction Management** | Decorator-based (auto begin/commit/rollback) | Session-based (manual) |
| **Query Logging** | Automatic via SQLAlchemy event hooks | Infrastructure lifecycle events only |
| **Error Codes** | Two-tier (`InfraErrorCode` + `DaoErrorCode`) | Single-tier (`InfraErrorCode` only) |
| **Connection Type** | Read/write split across labeled engines | Single Motor client (replica-aware) |
| **Framework** | Traditional + FastAPI | FastAPI optimized |
| **DAO Layer** | Required — `BaseHelperSqlDao` wraps queries | Not needed — Beanie is the active record |

### When to Use SQL

- Relational data with complex joins
- ACID transactions required
- Mature schema with referential integrity
- Traditional synchronous applications

### When to Use NoSQL

- Document-based data models
- High write throughput or flexible schema needed
- Async/FastAPI applications

---

## Key Benefits

**Reliability** — Battle-tested SQL connection pooling with health checks; MongoDB fail-fast ping and automatic Motor reconnection

**Performance** — Query timeouts, lock-free SQL reads, async Motor pooling, and connection reuse minimize latency

**Security** — SSL/TLS encryption, password redaction, statement hashing, and parameterized queries across both SQL and NoSQL

**Observability** — Structured `LogEvent` taxonomy, SQL pool metrics, and startup diagnostics for proactive monitoring

**Scalability** — Multi-database SQL routing and MongoDB replica set/sharded cluster support

---

## Documentation

| Document | Description |
|----------|-------------|
| [docs/SQL/SQL-DAO-DESIGN.md](docs/SQL/SQL-DAO-DESIGN.md) | SQL layer design, logging, error handling, transactions |
| [docs/SQL/API-REFERENCE.md](docs/SQL/API-REFERENCE.md) | Complete SQL API: Configuration, Driver, Connector, DAO, Decorator |
| [docs/NOSQL/NOSQL-DAO-DESIGN.md](docs/NOSQL/NOSQL-DAO-DESIGN.md) | NoSQL layer design, ODM integration, async patterns |
| [docs/NOSQL/API-REFERENCE.md](docs/NOSQL/API-REFERENCE.md) | Complete NoSQL API: Configuration, Driver, Connector, DAO, errors |

---
