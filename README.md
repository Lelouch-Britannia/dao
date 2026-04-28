# DAO SDK - Database Access Library

**Version:** 2.0.0  
**Status:** Production Ready

---

## Overview

DAO SDK is a comprehensive database access library that simplifies database operations across multiple
platforms. Built on industry-standard SQLAlchemy, it provides enterprise-grade connection management,
intelligent query handling, and robust operational monitoring—all through a clean, intuitive interface.

---

## Current Capabilities

### Multi-Database Support

Connect to multiple databases simultaneously with flexible configuration:

- **Primary and replica routing** - Direct queries to appropriate databases based on workload
- **Multiple database platforms** - PostgreSQL, MySQL, Microsoft SQL Server, SQLite
- **Environment-based configuration** - Manage connections across development, staging, and production
- **Dynamic connection pooling** - Automatic resource management with health monitoring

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

    subgraph Future["Phase 4: NoSQL - Planned"]
        MG[("MongoDB<br/>Motor + Beanie")]
    end

    Core -->|Production Ready| PG
    Core -->|Production Ready| MY
    Core -->|Production Ready| MS
    Core -->|Production Ready| SQ
    Core -.->|Coming Soon| MG

    style PG fill:#336791,stroke:#2d5a7b,color:#fff
    style MY fill:#00758f,stroke:#005a6f,color:#fff
    style MS fill:#cc2927,stroke:#a32020,color:#fff
    style SQ fill:#003b57,stroke:#002a3d,color:#fff
    style MG fill:#47a248,stroke:#388e3c,color:#fff
    style Core fill:#4a90e2,stroke:#357abd,color:#fff
    style DAO fill:#2c3e50,stroke:#34495e,color:#e2e8f0
    style SQL fill:#2d4a5a,stroke:#3a5a6a,color:#e2e8f0
    style Future fill:#4a4a2a,stroke:#5a5a3a,color:#e2e8f0
```

### Intelligent Query Management

Built-in protections for production workloads:

- **Query timeout protection** (180-second default) - Prevents long-running queries from exhausting resources
- **Lock-free reads** - READ UNCOMMITTED isolation for large table queries without blocking writes
- **Automatic transaction handling** - Write operations wrapped in transactions, reads optimized for performance
- **Connection injection** - Clean separation between business logic and connection management

### Configuration & Validation

Safe, validated database configurations:

- **YAML-based configuration** - Human-readable connection settings per environment
- **Automatic validation** - Port ranges, pool size limits, timeout coherence checks
- **Password security** - Automatic redaction in logs and error messages
- **SSL/TLS support** - Encrypted connections with custom certificate handling

### Operational Excellence

Production-ready monitoring and diagnostics:

- **Health checks** - Per-database health status with latency tracking
- **Query logging** - Automatic timing and operation tracking without exposing sensitive data
- **Pool metrics** - Real-time visibility into connection usage and availability
- **Structured error handling** - Categorized errors for faster diagnosis and resolution

### Developer Experience

Designed for productivity:

- **Decorator-based API** - Simple `@InjectConnection` decorator handles connection lifecycle
- **Pandas integration** - Direct query results to DataFrames for analysis
- **Type safety** - Pydantic-validated configurations catch errors early
- **Testing support** - Manual connection injection for isolated unit tests

---

## Future Roadmap

### Phase 3: Advanced Query Optimization

- **Async query execution** - Non-blocking database operations for high-concurrency workloads
- **Query debouncing** - Automatic deduplication of identical concurrent queries to reduce database load

### Phase 4: NoSQL Expansion

- **MongoDB support** - Native async integration using Motor and Beanie
- **Unified interface** - Consistent DAO patterns across SQL and NoSQL databases

---

## Quick Start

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

---

## Configuration Example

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

---

## Key Benefits

**Reliability** - Battle-tested connection pooling with automatic health checks and failover support

**Performance** - Query timeouts, lock-free reads, and connection reuse minimize latency and resource usage

**Security** - SSL/TLS encryption, password redaction, and SQL injection protection through parameterized queries

**Observability** - Built-in logging, metrics, and diagnostics for proactive monitoring

**Scalability** - Multi-database support with intelligent routing scales from development to enterprise

---
