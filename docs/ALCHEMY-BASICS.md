# SQLAlchemy Connection vs Raw DBAPI: Technical Comparison

## Executive Summary

This document provides a comprehensive visual and technical comparison between using **SQLAlchemy's
`Connection.execute(text())`** API versus **raw DBAPI `cursor.execute()`** for database operations.

**Key Finding:** For the DAO SDK, using SQLAlchemy's Connection API is the recommended approach as it preserves
critical functionality including query logging, performance metrics, transaction tracking, and result API features
that raw DBAPI access would eliminate.

---

## Table of Contents

1. [Execution Flow & Transaction Management](#1-execution-flow--transaction-management)
2. [Connection Pooling & Lifecycle](#2-connection-pooling--lifecycle)
3. [Result API Feature Matrix](#3-result-api-feature-matrix)
4. [Decision Matrix](#decision-matrix)

---

## 1. Execution Flow & Transaction Management

### Example Code & SQLAlchemy Logs

**✅ CORRECT - SQLAlchemy Managed Transaction:**

```python
from sqlalchemy import text

# Correct approach: Let SQLAlchemy manage transaction
with engine.connect() as conn:
    # Insert new user
    conn.execute(
        text("INSERT INTO users (username, email) VALUES (:user, :email)"),
        {"user": "john_doe", "email": "john@example.com"}
    )
    # Update related table in SAME transaction
    conn.execute(
        text("UPDATE user_stats SET total_users = total_users + 1")
    )
    # Both operations committed atomically
    conn.commit()
```

**SQLAlchemy Log Output (Synchronized State):**

```
INFO sqlalchemy.engine.Engine BEGIN (implicit)
INFO sqlalchemy.engine.Engine INSERT INTO users (username, email) VALUES (?, ?)
INFO sqlalchemy.engine.Engine [generated in 0.00018s] ('john_doe', 'john@example.com')
INFO sqlalchemy.engine.Engine UPDATE user_stats SET total_users = total_users + 1
INFO sqlalchemy.engine.Engine [generated in 0.00014s] ()
INFO sqlalchemy.engine.Engine COMMIT
INFO sqlalchemy.engine.Engine ROLLBACK  # Reset on Return
```

**❌ WRONG - Bypassing SQLAlchemy with Raw DBAPI Commit:**

```python
# WRONG: Mixing SQLAlchemy and raw DBAPI commit
with engine.connect() as conn:
    # SQLAlchemy thinks transaction started
    conn.execute(
        text("INSERT INTO users (username, email) VALUES (:user, :email)"),
        {"user": "john_doe", "email": "john@example.com"}
    )

    # BYPASS SQLAlchemy - commit directly on DBAPI! ⚠️
    conn.connection.commit()  # SQLAlchemy doesn't know about this!

    # SQLAlchemy thinks this is still in the SAME transaction
    conn.execute(
        text("UPDATE user_stats SET total_users = total_users + 1")
    )
    # But it's actually in a DIFFERENT transaction!
    conn.commit()
```

**SQLAlchemy Log Output (Desynchronized State):**

```
INFO sqlalchemy.engine.Engine BEGIN (implicit)
INFO sqlalchemy.engine.Engine INSERT INTO users (username, email) VALUES (?, ?)
INFO sqlalchemy.engine.Engine [generated in 0.00018s] ('john_doe', 'john@example.com')
# ⚠️ DBAPI commit happens here silently - no log! SQLAlchemy unaware!
INFO sqlalchemy.engine.Engine UPDATE user_stats SET total_users = total_users + 1
INFO sqlalchemy.engine.Engine [generated in 0.00014s] ()
INFO sqlalchemy.engine.Engine COMMIT
# Result: INSERT and UPDATE in SEPARATE transactions - atomicity violated!
```

---

### Execution Flow Diagram

This comprehensive diagram illustrates the complete execution flow including transaction lifecycle, comparing
SQLAlchemy's managed approach with raw DBAPI, and demonstrating the critical risk of transaction state
desynchronization.

```mermaid
%%{init: {'theme':'dark', 'themeVariables': { 'darkMode': true, 'background': '#1e1e1e', 'primaryColor': '#264f78', 'primaryTextColor': '#d4d4d4', 'primaryBorderColor': '#569cd6', 'lineColor': '#d4d4d4', 'secondaryColor': '#2d2d30', 'tertiaryColor': '#1e1e1e', 'noteTextColor': '#d4d4d4', 'noteBkgColor': '#264f78', 'noteBorderColor': '#569cd6', 'actorTextColor': '#d4d4d4', 'actorBorder': '#569cd6', 'actorBkg': '#264f78', 'activationBorderColor': '#569cd6', 'activationBkgColor': '#2d2d30', 'sequenceNumberColor': '#1e1e1e'}}}%%
sequenceDiagram
    autonumber
    participant App as Application
    participant Conn as SQLAlchemy Connection
    participant Pool as Connection Pool
    participant Events as Event Listeners
    participant DBAPI as DBAPI Connection
    participant DB as Database

    rect rgba(76, 175, 80, 0.2)
    note over App,DB: ✅ CORRECT: SQLAlchemy Connection.execute(text()) with Transaction
    App->>Conn: with engine.connect()
    Conn->>Pool: checkout connection
    Pool->>DBAPI: get pooled connection
    Conn-->>App: connection object

    App->>Conn: execute(text("INSERT..."))
    note right of Conn: TX State: AUTOBEGIN<br/>SQLAlchemy tracks: STARTED
    Conn->>Events: fire before_cursor_execute
    note right of Events: SQLQueryLogger.before_cursor_execute<br/>START TIMER
    Conn->>DBAPI: cursor.execute(compiled_sql, params)
    DBAPI->>DB: BEGIN (implicit)<br/>INSERT INTO users...
    note right of DB: TX State: IN_PROGRESS<br/>Database has open transaction
    DB-->>DBAPI: result rows
    DBAPI-->>Conn: cursor result
    Conn->>Events: fire after_cursor_execute
    note right of Events: SQLQueryLogger.after_cursor_execute<br/>STOP TIMER, LOG QUERY
    Conn->>Conn: wrap in CursorResult
    Conn-->>App: CursorResult

    App->>Conn: execute(text("UPDATE..."))
    note right of Conn: TX State: IN_PROGRESS<br/>SQLAlchemy tracks: SAME TX
    Conn->>Events: fire before_cursor_execute
    Conn->>DBAPI: cursor.execute(compiled_sql, params)
    DBAPI->>DB: UPDATE user_stats...<br/>(in SAME transaction)
    note right of DB: TX State: IN_PROGRESS<br/>Both ops in ONE transaction
    DB-->>DBAPI: result
    DBAPI-->>Conn: cursor result
    Conn->>Events: fire after_cursor_execute
    Conn-->>App: CursorResult

    App->>Conn: commit()
    note right of Conn: TX State: COMMITTING<br/>SQLAlchemy tracks: COMMITTED
    Conn->>DBAPI: connection.commit()
    DBAPI->>DB: COMMIT
    note right of DB: ✅ State SYNCHRONIZED<br/>SQLAlchemy: COMMITTED<br/>DBAPI: COMMITTED<br/>DB: COMMITTED

    App->>Conn: close() or context exit
    Conn->>DBAPI: rollback() (reset on return)
    note right of DBAPI: Cleanup any uncommitted state
    Conn->>Pool: return connection
    end

    rect rgba(244, 67, 54, 0.2)
    note over App,DB: ❌ WRONG: Mixing SQLAlchemy + Raw DBAPI commit()
    autonumber 1
    App->>Conn: with engine.connect()
    Conn->>Pool: checkout connection
    Pool->>DBAPI: get pooled connection
    Conn-->>App: connection object

    App->>Conn: execute(text("INSERT..."))
    note right of Conn: TX State: AUTOBEGIN<br/>SQLAlchemy tracks: STARTED
    note right of Events: ⚠️ Events fire normally
    Conn->>DBAPI: cursor.execute()
    DBAPI->>DB: BEGIN (implicit)<br/>INSERT INTO users...
    note right of DB: TX State: IN_PROGRESS
    DB-->>DBAPI: result
    DBAPI-->>Conn: cursor result
    Conn-->>App: CursorResult

    App->>DBAPI: .connection.commit()<br/>(BYPASS SQLAlchemy!)
    DBAPI->>DB: COMMIT
    note right of Conn: ⚠️ TX State: DESYNC!<br/>SQLAlchemy thinks: IN_PROGRESS<br/>DBAPI knows: COMMITTED<br/>DB knows: COMMITTED
    note right of Events: ⚠️ NO COMMIT EVENT FIRED<br/>SQLQueryLogger unaware!

    App->>Conn: execute(text("UPDATE..."))
    note right of Conn: TX State: BROKEN<br/>SQLAlchemy thinks: SAME TX<br/>Reality: NEW TX!
    Conn->>DBAPI: cursor.execute()
    DBAPI->>DB: BEGIN (implicit - NEW TX!)<br/>UPDATE user_stats...
    note right of DB: ⚠️ TX State: ATOMICITY VIOLATED<br/>INSERT in TX1 (committed)<br/>UPDATE in TX2 (separate!)
    DB-->>DBAPI: result
    DBAPI-->>Conn: cursor result
    Conn-->>App: CursorResult

    App->>Conn: commit()
    note right of Conn: TX State: CONFUSED<br/>SQLAlchemy thinks: commit TX1<br/>Reality: commit TX2
    Conn->>DBAPI: connection.commit()
    DBAPI->>DB: COMMIT
    note right of DB: ❌ DISASTER<br/>Two separate transactions!<br/>Atomicity guarantee lost!

    App->>Conn: close()
    Conn->>DBAPI: rollback()
    Conn->>Pool: return connection
    end
```

### Key Observations

**✅ Correct Pattern - SQLAlchemy Managed Transactions (Steps 1-20):**

- **Transaction State Tracking:** SQLAlchemy maintains synchronization between Connection, DBAPI, and Database
  states
- **Autobegin Behavior:** Transaction starts automatically on first `execute()` (step 5)
- **Event System Integration:** All operations logged via `before_cursor_execute` / `after_cursor_execute` events
- **Atomic Operations:** INSERT (step 7) and UPDATE (step 13) execute in the SAME transaction
- **Clean State Management:** `commit()` synchronizes all three layers (step 17),
  `rollback()` cleans up on return (step 19)
- **Results API:** Rich `CursorResult` with `.scalars()`, `.mappings()`, `.one()`, etc.

**❌ Problematic Pattern - Bypassing SQLAlchemy (Steps 21-40):**

- **Transaction State Desynchronization:** Calling `dbapi_conn.commit()` directly (step 29) breaks synchronization
- **Lost Tracking:** SQLAlchemy thinks transaction is IN_PROGRESS while DBAPI/DB know it's COMMITTED
- **Event System Bypassed:** No commit event fired (step 30), `SQLQueryLogger` has incomplete view
- **Atomicity Violation:** INSERT (step 27) and UPDATE (step 33) end up in SEPARATE transactions
- **Unpredictable Behavior:** Second `commit()` (step 37) commits a different transaction than application expects
- **Debugging Nightmare:** Logs show one transaction, but database sees two separate transactions

---

### Transaction State Synchronization

**Key Quote from SQLAlchemy Documentation:**
> "if these operations are performed on the DBAPI connection directly, the owning Connection will not be aware of
> these changes in state"

**Critical Implications:**

| Layer | Correct Pattern (Step 17) | Broken Pattern (Step 29-30) |
|-------|---------------------------|-----------------------------|
| **SQLAlchemy Connection** | State: COMMITTED | State: IN_PROGRESS (wrong!) |
| **DBAPI Connection** | State: COMMITTED | State: COMMITTED |
| **Database** | State: COMMITTED | State: COMMITTED |
| **Atomicity** | ✅ Both ops in ONE transaction | ❌ Ops split across TWO transactions |
| **Event Logging** | ✅ All events fired | ❌ Commit event missing |
| **Debugging** | ✅ Logs match reality | ❌ Logs show fiction |

---

## 2. Connection Pooling & Lifecycle

### Pooling Example Code & SQLAlchemy Logs

**Request 1 - Transaction with Commit:**

```python
# Request 1: Perform updates in a transaction
with engine.connect() as conn:
    conn.execute(text("SELECT COUNT(*) FROM orders WHERE status = :status"), {"status": "pending"})
    conn.execute(text("UPDATE orders SET status = :new WHERE status = :old"),
                 {"new": "processing", "old": "pending"})
    conn.commit()
# Connection returned to pool with ROLLBACK (cleanup uncommitted state)
```

**SQLAlchemy Log Output:**

```
INFO sqlalchemy.engine.Engine BEGIN (implicit)
INFO sqlalchemy.engine.Engine SELECT COUNT(*) FROM orders WHERE status = ?
INFO sqlalchemy.engine.Engine [generated in 0.00015s] ('pending',)
INFO sqlalchemy.engine.Engine UPDATE orders SET status = ? WHERE status = ?
INFO sqlalchemy.engine.Engine [generated in 0.00021s] ('processing', 'pending')
INFO sqlalchemy.engine.Engine COMMIT
INFO sqlalchemy.engine.Engine ROLLBACK  # Reset on Return - cleanup
```

**Request 2 - Reuses Same Connection:**

```python
# Request 2: Fresh transaction on reused connection
with engine.connect() as conn:
    result = conn.execute(text("SELECT COUNT(*) FROM orders WHERE status = :status"),
                         {"status": "processing"})
    count = result.scalar()
# Clean state guaranteed - no residual transaction state from Request 1
```

**SQLAlchemy Log Output:**

```
INFO sqlalchemy.engine.Engine BEGIN (implicit)  # Fresh transaction
INFO sqlalchemy.engine.Engine SELECT COUNT(*) FROM orders WHERE status = ?
INFO sqlalchemy.engine.Engine [generated in 0.00013s] ('processing',)
INFO sqlalchemy.engine.Engine ROLLBACK  # Reset on Return
```

---

### Connection Pooling Diagram

This diagram shows how connection pooling works across multiple requests and the "Reset On Return" behavior.

```mermaid
%%{init: {'theme':'dark', 'themeVariables': { 'darkMode': true, 'background': '#1e1e1e', 'primaryColor': '#264f78', 'primaryTextColor': '#d4d4d4', 'primaryBorderColor': '#569cd6', 'lineColor': '#d4d4d4', 'secondaryColor': '#2d2d30', 'tertiaryColor': '#1e1e1e', 'noteTextColor': '#d4d4d4', 'noteBkgColor': '#264f78', 'noteBorderColor': '#569cd6', 'actorTextColor': '#d4d4d4', 'actorBorder': '#569cd6', 'actorBkg': '#264f78', 'activationBorderColor': '#569cd6', 'activationBkgColor': '#2d2d30', 'sequenceNumberColor': '#1e1e1e'}}}%%
sequenceDiagram
    autonumber
    participant App1 as Request 1
    participant Conn1 as Connection 1
    participant Pool as Pool (size=5)
    participant DBAPI1 as DBAPI Conn #1
    participant App2 as Request 2
    participant Conn2 as Connection 2
    participant DB as Database

    rect rgba(76, 175, 80, 0.2)
    note over App1,DB: Request 1: SQLAlchemy Connection Management
    App1->>Pool: engine.connect()
    Pool->>DBAPI1: checkout (idle connection)
    Pool-->>Conn1: Connection wrapper
    Conn1-->>App1: connection object

    App1->>Conn1: execute(text("SELECT ..."))
    note right of Conn1: Autobegin: transaction starts
    Conn1->>DBAPI1: cursor.execute()
    DBAPI1->>DB: BEGIN (implicit)
    DB-->>DBAPI1: result

    App1->>Conn1: execute(text("UPDATE ..."))
    Conn1->>DBAPI1: cursor.execute()
    DBAPI1->>DB: UPDATE (in transaction)

    App1->>Conn1: commit()
    Conn1->>DBAPI1: connection.commit()
    DBAPI1->>DB: COMMIT

    App1->>Conn1: close()
    Conn1->>DBAPI1: rollback() [Reset on Return]
    note right of DBAPI1: Cleanup any uncommitted state
    Conn1->>Pool: return connection
    Pool->>Pool: connection marked idle
    end

    rect rgba(33, 150, 243, 0.2)
    note over App2,DB: Request 2: Reuses Same DBAPI Connection
    App2->>Pool: engine.connect()
    Pool->>DBAPI1: checkout (same connection!)
    note right of Pool: ✅ Connection already pooled,<br/>clean state guaranteed
    Pool-->>Conn2: Connection wrapper
    Conn2-->>App2: connection object

    App2->>Conn2: execute(text("SELECT ..."))
    note right of Conn2: Autobegin: new transaction
    Conn2->>DBAPI1: cursor.execute()
    DBAPI1->>DB: BEGIN (implicit)
    DB-->>DBAPI1: result

    App2->>Conn2: close()
    Conn2->>DBAPI1: rollback() [Reset on Return]
    Conn2->>Pool: return connection
    end
```

### Pooling Key Observations

**Connection Pooling Benefits (Both Approaches):**

- Same physical DBAPI connection reused across requests
- Pool manages connection lifecycle and health
- Reduces connection overhead (no repeated TCP handshake)

**"Reset On Return" Behavior (SQLAlchemy Specific):**

- Automatic `rollback()` on connection checkin ensures clean state
- Prevents transaction leaks between requests
- Guarantees isolation across different application requests

---

## 3. Result API Feature Matrix

This diagram compares the rich `CursorResult` API versus the minimal raw cursor interface.

```mermaid
%%{init: {'theme':'dark', 'themeVariables': { 'darkMode': true, 'background': '#1e1e1e', 'primaryColor': '#264f78', 'secondaryColor': '#2d2d30', 'tertiaryColor': '#1e1e1e', 'primaryTextColor': '#d4d4d4', 'lineColor': '#d4d4d4', 'textColor': '#d4d4d4', 'mainBkg': '#264f78', 'secondBkg': '#2d2d30', 'border1': '#569cd6', 'border2': '#569cd6'}}}%%
graph LR
    subgraph CURSOR_RESULT["✅ CursorResult from connection.execute()"]
        A1[CursorResult Object]
        A1 --> B1[Navigation Methods]
        A1 --> C1[Transformation Methods]
        A1 --> D1[Validation Methods]
        A1 --> E1[Metadata Access]

        B1 --> B11[.fetchone]
        B1 --> B12[.fetchmany]
        B1 --> B13[.fetchall]
        B1 --> B14[.first - get 1st row]
        B1 --> B15[.all - return sequence]

        C1 --> C11[.scalars - get column values]
        C1 --> C12[.mappings - get dicts]
        C1 --> C13[.columns - select subset]
        C1 --> C14[.partitions - chunked iteration]
        C1 --> C15[.unique - deduplicate rows]

        D1 --> D11[.one - expect exactly 1]
        D1 --> D12[.one_or_none - expect 0 or 1]
        D1 --> D13[.scalar_one - 1 value only]

        E1 --> E11[.rowcount - accurate]
        E1 --> E12[.keys - column names]
        E1 --> E13[.inserted_primary_key]
        E1 --> E14[.returns_rows - bool]

        style A1 fill:#4caf50,stroke:#81c784,color:#1e1e1e
        style B1 fill:#2d5016,stroke:#4caf50,color:#d4d4d4
        style C1 fill:#2d5016,stroke:#4caf50,color:#d4d4d4
        style D1 fill:#2d5016,stroke:#4caf50,color:#d4d4d4
        style E1 fill:#2d5016,stroke:#4caf50,color:#d4d4d4
    end

    subgraph RAW_CURSOR["❌ Raw DBAPI Cursor"]
        A2[DBAPI Cursor Object]
        A2 --> B2[Basic Methods ONLY]
        A2 --> C2[NO Transformations]
        A2 --> D2[NO Validations]
        A2 --> E2[Limited Metadata]

        B2 --> B21[.fetchone]
        B2 --> B22[.fetchmany]
        B2 --> B23[.fetchall]
        B2 --> B24[❌ No .first]
        B2 --> B25[❌ No .all]

        C2 --> C21[❌ No .scalars]
        C2 --> C22[❌ No .mappings]
        C2 --> C23[❌ No .columns]
        C2 --> C24[❌ No .partitions]
        C2 --> C25[❌ No .unique]

        D2 --> D21[❌ No .one]
        D2 --> D22[❌ No .one_or_none]
        D2 --> D23[❌ No .scalar_one]

        E2 --> E21[.rowcount - unreliable]
        E2 --> E22[.description - raw]
        E2 --> E23[❌ No .inserted_primary_key]
        E2 --> E24[❌ No .returns_rows]

        style A2 fill:#f44336,stroke:#e57373,color:#1e1e1e
        style B2 fill:#5d1f1f,stroke:#f44336,color:#d4d4d4
        style C2 fill:#5d1f1f,stroke:#f44336,color:#d4d4d4
        style D2 fill:#5d1f1f,stroke:#f44336,color:#d4d4d4
        style E2 fill:#5d1f1f,stroke:#f44336,color:#d4d4d4
    end

    classDef darkNode fill:#264f78,stroke:#569cd6,color:#d4d4d4
```

### Feature Breakdown

**Navigation Methods:**

- `.first()` - Convenience for getting first row without manual iteration
- `.all()` - Returns sequence for easier manipulation vs `.fetchall()`

**Transformation Methods (CRITICAL for DAO SDK):**

- `.scalars()` - Extract single column (e.g., list of IDs)
- `.mappings()` - Dict-like rows for easier access by column name
- `.columns()` - Project specific columns from result
- `.partitions()` - Batch processing support (important for `yield_per`)
- `.unique()` - Deduplicate results (useful for ORM joins)

**Validation Methods (IMPORTANT for API contracts):**

- `.one()` - Raises exception if not exactly 1 row (enforces contract)
- `.one_or_none()` - Safe single-row retrieval
- `.scalar_one()` - Single value with validation

**Metadata Access:**

- `.rowcount` - Accurate for all statements (with `preserve_rowcount=True`)
- `.inserted_primary_key` - Retrieve generated PKs on INSERT
- `.keys()` - Column names for dynamic handling

---

## Decision Matrix

| Capability | `connection.execute(text())` | Raw `cursor.execute()` | Impact on DAO SDK |
|------------|------------------------------|------------------------|-------------------|
| **Query Logging (SQLQueryLogger)** | ✅ Automatic | ❌ Manual implementation needed | **CRITICAL** - Lose all monitoring |
| **Query Timing** | ✅ Automatic via events | ❌ Manual timing needed | **HIGH** - No performance metrics |
| **Connection Pooling** | ✅ Works | ✅ Works (via connection.connection) | None - both work |
| **Transaction Tracking** | ✅ Synchronized | ⚠️ Risk of desync | **HIGH** - Atomicity violations |
| **Result Helpers** (.scalars, .one, etc.) | ✅ 20+ methods | ❌ Only .fetchone/all | **MEDIUM** - More boilerplate code |
| **Parameter Style** | Named (`:param`) | Dialect-specific (`?`, `%(name)s`) | **LOW** - One-time migration |
| **Execution Options** (yield_per, etc.) | ✅ Supported | ❌ Not available | **MEDIUM** - Batch processing harder |
| **SQL Compilation Caching** | ✅ Enabled (default 10k cache) | ❌ No caching | **MEDIUM** - Performance impact |
| **Dialect Abstraction** | ✅ Handles differences | ❌ Manual per-dialect code | **LOW** - Currently MSSQL-focused |

### Recommendation

**Use `connection.execute(text())` with named parameters (`:param`)** for the following reasons:

1. **Preserves `SQLQueryLogger`** - Your entire monitoring/logging infrastructure stays intact
2. **Transaction Safety** - No risk of state desynchronization
3. **Rich Result API** - `.scalars()`, `.one()`, etc. reduce boilerplate
4. **Execution Options** - `yield_per` crucial for batch processing
5. **Future-Proof** - Dialect abstraction enables multi-DB support

**Only migrate parameter syntax:** `?` → `:param_name`, `[val1, val2]` → `{"param_name": val1, ...}`

---

## Conclusion

The choice between SQLAlchemy `Connection` and raw DBAPI comes down to **abstraction vs control**:

**SQLAlchemy Connection Advantages:**

- ✅ Event system for query logging and timing (via `ConnectionEvents`)
- ✅ Rich `CursorResult` API with 20+ convenience methods
- ✅ Transaction state tracking and synchronization
- ✅ Execution options (`stream_results`, `yield_per`, `isolation_level`)
- ✅ SQL compilation caching for improved performance
- ✅ Dialect abstraction for multi-database support

**Raw DBAPI Advantages:**

- ✅ Direct control over DBAPI-specific features
- ✅ Access to specialized methods (`callproc()`, `nextset()`)
- ✅ No abstraction overhead
- ✅ Native DBAPI parameter styles

**Key Trade-off:**
Raw DBAPI provides lower-level control at the cost of losing SQLAlchemy's infrastructure benefits. For most use
cases, the benefits of `connection.execute(text())` outweigh the minor convenience of direct DBAPI access.

**Recommendation:** Use `connection.execute(text())` as the default approach, reserving raw DBAPI access only for
specialized scenarios that require DBAPI-specific functionality not exposed by SQLAlchemy.

---

## References

- [SQLAlchemy 2.0 Documentation: Working with Engines and Connections](https://docs.sqlalchemy.org/en/20/core/connections.html)
- [SQLAlchemy 2.0 Documentation: Working with Driver SQL and Raw DBAPI Connections](https://docs.sqlalchemy.org/en/20/core/connections.html#working-with-driver-sql-and-raw-dbapi-connections)
- [SQLAlchemy 2.0 Documentation: Using Server Side Cursors](https://docs.sqlalchemy.org/en/20/core/connections.html#using-server-side-cursors-a-k-a-stream-results)
- DAO SDK `driver.py` - `SQLQueryLogger` implementation
- DAO SDK `base_sql_dao.py` - Current query execution patterns
