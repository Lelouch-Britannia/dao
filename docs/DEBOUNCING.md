# Query Debouncing Prevention

Debouncing = collapsing multiple identical requests within a short time window into a single execution.
The first caller runs the query; subsequent callers within the window receive the same result.

## Design Decision

**Approach:** Optional decorator-level query deduplication using in-memory hash + time window — **NOT** a global cache layer.

**Rationale:**

- No external dependency (Redis, Memcached)
- Scoped per DAO instance (no cross-service leakage)
- Only for read operations (writes must always execute)
- Short TTL (1-5 seconds) — prevents stale data while collapsing bursts
- Thread-safe via `threading.Lock` (sync) or `asyncio.Lock` (async)

### 1.1 NEW: `query_dedup.py` — Deduplication Cache

```python
# File: daolib/dao/sql/query_dedup.py

"""In-memory query deduplication to prevent rapid-fire identical queries."""

import hashlib
import threading
import time
from dataclasses import dataclass, field
from typing import Any, Optional


@dataclass
class CachedResult:
    """Cached query result with expiry.

    Attributes:
        result: Query result (list[Row] or CursorResult)
        timestamp: When the result was cached (time.monotonic)
        query_hash: SHA-256 hash of query + params
    """
    result: Any
    timestamp: float
    query_hash: str


class QueryDeduplicator:
    """Thread-safe in-memory query deduplication cache.

    Design:
    - Key = SHA-256(query_string + serialized_params)
    - TTL = configurable window (default 2 seconds)
    - Max entries = bounded to prevent memory leaks (default 1000)
    - Eviction = lazy (check on get) + periodic sweep
    - Thread-safe via threading.Lock

    HINT — Implementation Steps:
    1. _cache: dict[str, CachedResult] with Lock
    2. get(query, params) → Optional[CachedResult]
       - Hash query + params
       - Check if hash exists and not expired
       - Return result or None
    3. put(query, params, result) → None
       - Hash query + params
       - Store CachedResult with current timestamp
       - Evict expired entries if cache exceeds max_entries
    4. _make_key(query, params) → str
       - SHA-256 of query + json.dumps(params, sort_keys=True, default=str)
    5. clear() → None
       - Flush all entries
    6. stats() → dict
       - hits, misses, evictions, current_size
    """

    def __init__(self, ttl_seconds: float = 2.0, max_entries: int = 1000):
        """Initialize deduplicator.

        Args:
            ttl_seconds: Time window for deduplication (default: 2s)
            max_entries: Max cached entries before forced eviction

        HINT:
        - self._cache: dict[str, CachedResult] = {}
        - self._lock = threading.Lock()
        - self._hits = 0, self._misses = 0, self._evictions = 0
        """
        pass

    def get(self, query: str, params: list[Any]) -> Optional[Any]:
        """Check if a recent identical query result exists.

        HINT:
        - Compute key = self._make_key(query, params)
        - with self._lock:
        -     if key in self._cache:
        -         entry = self._cache[key]
        -         if (time.monotonic() - entry.timestamp) < self._ttl:
        -             self._hits += 1
        -             return entry.result
        -         else:
        -             del self._cache[key]  # Expired
        -     self._misses += 1
        -     return None
        """
        pass

    def put(self, query: str, params: list[Any], result: Any) -> None:
        """Cache a query result for deduplication.

        HINT:
        - Compute key = self._make_key(query, params)
        - with self._lock:
        -     self._cache[key] = CachedResult(result=result,
        -         timestamp=time.monotonic(), query_hash=key)
        -     if len(self._cache) > self._max_entries:
        -         self._evict_expired()
        """
        pass

    def _make_key(self, query: str, params: list[Any]) -> str:
        """Generate cache key from query + params.

        HINT:
        - Normalize query whitespace (strip, collapse spaces)
        - Serialize params: json.dumps(params, sort_keys=True, default=str)
        - Return hashlib.sha256(f"{query}|{param_str}".encode()).hexdigest()
        """
        pass

    def _evict_expired(self) -> None:
        """Remove expired entries (called under lock).

        HINT:
        - now = time.monotonic()
        - expired = [k for k, v in self._cache.items()
        -            if (now - v.timestamp) >= self._ttl]
        - for k in expired: del self._cache[k]
        - self._evictions += len(expired)
        """
        pass

    def clear(self) -> None:
        """Flush all cached entries."""
        pass

    def stats(self) -> dict:
        """Return cache statistics.

        Returns:
            {"hits": int, "misses": int, "evictions": int,
             "current_size": int, "ttl_seconds": float}
        """
        pass
```

### 1.2 Wire Deduplication into `InjectConnection`

```python
# File: daolib/dao/sql/decorator.py

class InjectConnection:
    def __init__(self, *, is_write: bool = False, db_label: str | None = None,
                 query_timeout: int | None = None, nolock: bool = False,
                 deduplicate: bool = False):
        """
        Args:
            deduplicate: If True, enables query deduplication for this method.
                        Only applied to read operations (is_write=False).

        HINT:
        - Validate: deduplicate=True + is_write=True should raise ValueError
        - Deduplicator is per-DAO-instance (accessed via instance._deduplicator)
        - If instance doesn't have _deduplicator, skip (graceful degradation)
        """
        pass

    def __call__(self, func):
        @wraps(func)
        def wrapper(instance, *args, **kwargs):
            # ... existing connection logic ...

            # HINT: Deduplication flow (read operations only):
            #   if self.deduplicate and not self.is_write:
            #       dedup = getattr(instance, "_deduplicator", None)
            #       if dedup:
            #           # Extract query from args (positional) or kwargs
            #           # Check cache: cached = dedup.get(query, params)
            #           # If cached: return cached (skip DB call)
            #           # If not: execute query, store result, return
            #
            # IMPORTANT: Deduplication wraps the ENTIRE decorated method,
            #   not individual SQL calls. The hash key should incorporate
            #   the method name + all args for correctness.
            #
            # Alternative simpler approach:
            #   Hash on func.__qualname__ + str(args) + str(kwargs)
            #   This deduplicates at the DAO method level (coarser but safer)
            pass
        return wrapper
```

### 1.3 Integrate into `BaseHelperSqlDao`

```python
# File: daolib/dao/sql/base_sql_dao.py

from daolib.dao.sql.query_dedup import QueryDeduplicator

class BaseHelperSqlDao(BaseDAOInterface):
    def __init__(self, factory: ConnectionFactory, default_label: str | None = None,
                 enable_dedup: bool = False, dedup_ttl: float = 2.0):
        """
        Args:
            enable_dedup: Enable query deduplication for @InjectConnection(deduplicate=True)
            dedup_ttl: Deduplication time window in seconds

        HINT:
        - self._deduplicator = QueryDeduplicator(ttl_seconds=dedup_ttl) if enable_dedup else None
        - Decorator checks for self._deduplicator existence
        """
        self.factory = factory
        self.default_label = default_label
        # self._deduplicator = QueryDeduplicator(dedup_ttl) if enable_dedup else None
```

---
