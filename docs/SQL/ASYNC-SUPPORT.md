# Async Query Support

**Approach:** Parallel async classes alongside sync — **NOT** replacing sync.

**Rationale:**

- Sync consumers (Flyte tasks, scripts) must not break
- Async requires different SQLAlchemy engine (`create_async_engine`) and different driver packages
- Clean separation avoids conditional logic pollution in sync code path

## Async Driver Support Matrix

| Dialect | Async Driver | Package | Maturity |
|---------|-------------|---------|----------|
| PostgreSQL | `asyncpg` | `sqlalchemy[asyncio]` + `asyncpg` | Production-ready |
| MySQL | `aiomysql` | `sqlalchemy[asyncio]` + `aiomysql` | Stable |
| MSSQL | `aioodbc` | `aioodbc` | Experimental — **consider sync fallback** |
| SQLite | `aiosqlite` | `aiosqlite` | Dev/test only |

### 1.1 NEW: `async_database_connection.py`

```python
# File: daolib/drivers/sql/async_database_connection.py

"""Async variant of DatabaseConnection using SQLAlchemy async engine."""

import logging
import threading
from typing import Optional

from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine, create_async_engine

from daolib.drivers.sql.config import DbConnectionEntry
from daolib.drivers.sql.database_connection import HealthStatus, PoolMetrics


logger = logging.getLogger(__name__)


class AsyncDatabaseConnection:
    """Manages a single async SQLAlchemy engine for one labeled database.

    Design: Mirrors DatabaseConnection API but uses AsyncEngine.
    Thread-safe lazy initialization with double-checked locking (same pattern).

    HINT — Key Differences from sync DatabaseConnection:
    - create_async_engine() instead of create_engine()
    - Connection string prefix changes:
        postgresql+psycopg2:// → postgresql+asyncpg://
        mysql+pymysql:// → mysql+aiomysql://
        mssql+pyodbc:// → mssql+aioodbc:// (experimental)
    - get_connection() is async context manager
    - check_health() is async
    - dispose() is async (engine.dispose() is awaitable)
    """

    def __init__(self, label: str, config: DbConnectionEntry, *, critical: bool = True):
        """Initialize async database connection (engine created lazily).

        HINT:
        - Same init as sync DatabaseConnection
        - Store config, label, critical
        - _engine: AsyncEngine | None = None
        - _lock = threading.Lock() (init is sync, only connect is async)
        - _initialized = False
        """
        pass

    async def _initialize(self) -> None:
        """Create async SQLAlchemy engine.

        HINT:
        - Use double-checked locking (same pattern as sync)
        - Build async URI: replace sync driver prefix with async driver
          e.g., postgresql+psycopg2:// → postgresql+asyncpg://
        - create_async_engine(async_uri, pool_size=..., ...)
        - Register query logging (async events differ slightly)
        - Connectivity ping: async with engine.connect() as conn: await conn.execute(text("SELECT 1"))
        """
        pass

    async def get_connection(self) -> AsyncConnection:
        """Get async database connection from engine pool.

        HINT:
        - if not self._initialized: await self._initialize()
        - return self._engine.connect()  # Returns AsyncConnection context manager
        - Caller uses: async with db_conn.get_connection() as conn:

        Returns:
            AsyncConnection
        """
        pass

    async def check_health(self) -> HealthStatus:
        """Async health check with latency measurement.

        HINT:
        - Same logic as sync but with await
        - async with self._engine.connect() as conn:
        -     await conn.execute(text("SELECT 1"))
        - Return same HealthStatus dataclass (Pydantic model is sync-safe)
        """
        pass

    def get_pool_metrics(self) -> PoolMetrics:
        """Get pool metrics (sync — pool stats are not async).

        HINT: Same as sync DatabaseConnection.get_pool_metrics()
        """
        pass

    async def dispose(self) -> None:
        """Dispose async engine.

        HINT:
        - await self._engine.dispose()
        - Set _engine = None, _initialized = False under lock
        """
        pass
```

### 1.2 NEW: `async_decorator.py`

```python
# File: daolib/dao/sql/async_decorator.py

"""Async connection injection decorator."""

from collections.abc import Callable
from functools import wraps
from typing import Any, Optional

from sqlalchemy.ext.asyncio import AsyncConnection


class AsyncInjectConnection:
    """Async variant of InjectConnection.

    HINT — Key Differences:
    - wrapper is an async function
    - Uses `async with db_conn.get_connection() as conn:`
    - Transaction: `async with conn.begin():`
    - Supports same db_label, query_timeout, nolock params
    - Manual injection check: isinstance(args[0], AsyncConnection)
    """

    def __init__(self, *, is_write: bool = False, db_label: str | None = None,
                 query_timeout: int | None = None, nolock: bool = False):
        """Same params as sync InjectConnection.

        HINT: Validate nolock + is_write conflict at init time (same as sync).
        """
        pass

    def __call__(self, func: Callable[..., Any]) -> Callable[..., Any]:
        @wraps(func)
        async def wrapper(instance, *args, **kwargs):
            """
            HINT:
            - Check for manual AsyncConnection injection (testing)
            - Get factory from instance.factory (can be AsyncConnectionFactory or shared)
            - Resolve label (explicit or default_label)
            - Get AsyncDatabaseConnection from factory
            - async with db_conn.get_connection() as conn:
            -     if self.is_write:
            -         async with conn.begin():
            -             return await func(instance, conn, *args, **kwargs)
            -     else:
            -         # Apply nolock + timeout execution_options
            -         return await func(instance, conn, *args, **kwargs)
            """
            pass
        return wrapper
```

### 1.3 NEW: `async_base_sql_dao.py`

```python
# File: daolib/dao/sql/async_base_sql_dao.py

"""Async base DAO for SQL execution."""

from typing import Any, Optional

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection
from sqlalchemy.engine import CursorResult, Row

from daolib.constants import DaoErrorCode
from daolib.exceptions import SqlDaoException


class AsyncBaseHelperSqlDao:
    """Async variant of BaseHelperSqlDao.

    HINT — Key Differences:
    - All query methods are async
    - Uses AsyncConnection (from decorator or manual injection)
    - result = await connection.execute(text(query), params)
    - Exception mapping identical to sync version
    - No pandas support initially (read_sql is sync-only)
      → Consider: run_sync() adapter or async DataFrame libs
    """

    def __init__(self, factory, default_label: str | None = None):
        """Same as sync BaseHelperSqlDao.

        HINT: factory can be ConnectionFactory with get_async_database() method
        or a separate AsyncConnectionFactory. Design choice TBD.
        """
        self.factory = factory
        self.default_label = default_label

    async def _execute_query(self, connection: AsyncConnection, query: str,
                              params: list[Any]) -> CursorResult:
        """Execute DML statement asynchronously.

        HINT:
        - result = await connection.execute(text(query), params)
        - Same exception mapping as sync _execute_query
        - IntegrityError, OperationalError, etc. still raised by async driver
        """
        pass

    async def _execute_and_retrieve(self, connection: AsyncConnection, query: str,
                                      params: list[Any]) -> list[Row]:
        """Execute SELECT and return rows asynchronously.

        HINT:
        - result = await connection.execute(text(query), params)
        - rows = result.fetchall()  # fetchall() is sync on CursorResult
        - For streaming: result.yield_per(1000) or async for row in result:
        """
        pass

    async def read(self, connection: AsyncConnection, query: str,
                   params: list[Any]) -> list[Row]:
        """Async SELECT."""
        return await self._execute_and_retrieve(connection, query, params)

    async def insert(self, connection: AsyncConnection, query: str,
                     params: list[Any]) -> CursorResult:
        """Async INSERT."""
        return await self._execute_query(connection, query, params)

    async def update(self, connection: AsyncConnection, query: str,
                     params: list[Any]) -> CursorResult:
        """Async UPDATE."""
        return await self._execute_query(connection, query, params)

    async def delete(self, connection: AsyncConnection, query: str,
                     params: list[Any]) -> CursorResult:
        """Async DELETE."""
        return await self._execute_query(connection, query, params)
```

---
