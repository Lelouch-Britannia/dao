import logging
import threading
import time
from dataclasses import dataclass

from pydantic import BaseModel, Field
from sqlalchemy import text
from sqlalchemy.engine import Connection, Engine
from sqlalchemy.exc import OperationalError

from daolib.constants import InfraErrorCode, LogEvent
from daolib.drivers.sql.config import DbConnectionEntry
from daolib.drivers.sql.driver import SQLDriver
from daolib.exceptions import SqlDaoException
from daolib.logger import LogBuilder


logger = logging.getLogger(__name__)


@dataclass
class PoolMetrics:
    """Connection pool metrics for a single database label.

    Attributes:
        host_label: Database host identifier (e.g., 'db.prod.com:5432')
        label: Database label (e.g., 'prod-primary')
        pool_size: Configured pool size
        checked_out: Currently active connections
        checked_in: Available connections in pool
        overflow: Overflow connections created
        total: Total connections (pool + overflow)

    Note:
        Metrics are per-label (per-engine). Multiple labels can point to same host.
        Use ConnectionFactory.get_host_pool_summary() for DB instance-level aggregation.

    """

    host_label: str
    label: str
    pool_size: int
    checked_out: int
    checked_in: int
    overflow: int
    total: int


class HealthStatus(BaseModel):
    """Health check result for a single database.

    Attributes:
        label: Database label
        status: 'healthy', 'unhealthy', or 'degraded'
        latency_ms: Connection check latency (None if unhealthy)
        error: Error message if unhealthy (None if healthy)
        critical: Whether this database is critical

    """

    label: str = Field(..., description="Database label")
    status: str = Field(
        ..., description="Health status ('healthy', 'unhealthy', or 'degraded')"
    )
    latency_ms: float | None = Field(
        None, description="Latency in milliseconds (None if unhealthy)"
    )
    error: str | None = Field(None, description="Error message if unhealthy")
    critical: bool = Field(
        default=True, description="Whether this database is critical for overall health"
    )


class DatabaseConnection:
    """Manages a single SQLAlchemy engine for one labeled database.

    Design: One engine per label (label encodes role: primary=R/W, secondary=R/O).
    Thread-safe lazy initialization with double-checked locking.

    Usage:
        db_conn = DatabaseConnection(label="prod-primary", config=config)
        with db_conn.get_connection() as conn:
            result = conn.execute(text("SELECT * FROM users"))
    """

    def __init__(
        self, label: str, config: DbConnectionEntry, *, critical: bool = True
    ) -> None:
        """Initialize database connection (engine created lazily on first use).

        Args:
            label: Database label (e.g., 'prod-primary', 'dev-secondary')
            config: DbConnectionEntry with connection parameters
            critical: Whether this database is critical for overall health

        """
        self._label = label
        self._config = config
        self._critical = critical

        # Engine state (None until first get_connection() call)
        self._engine: Engine | None = None

        # Thread-safe lazy initialization
        self._lock = threading.Lock()
        self._initialized = False

    def _initialize(self) -> None:
        """Create SQLAlchemy engine with thread-safe double-checked locking."""
        # Fast path: check without lock
        if self._initialized:
            return

        # Slow path: acquire lock and check again to prevent race conditions
        with self._lock:
            if self._initialized:
                return  # Another thread initialized while we waited

            # Create engine using SQLDriver
            self._engine = SQLDriver(config=self._config, label=self._label).connect()

            # Log initialization success
            LogBuilder(logger).event(LogEvent.SQL_INIT).success().field(
                "db.label", self._label
            ).field(
                "db.dialect",
                self._engine.dialect.name,
            ).field("db.host", self._config.safe_host_label()).field(
                "db.name", self._config.database
            ).msg(
                "Database connection initialized",
            ).emit()

            # Mark as initialized (must be last operation under lock)
            self._initialized = True

    def get_connection(self) -> Connection:
        """Get a database connection from the engine pool.

        Returns:
            SQLAlchemy Connection object

        Raises:
            SqlDaoException: If connection cannot be acquired

        """
        # Ensure engine is initialized (lazy initialization on first call)
        if not self._initialized:
            self._initialize()

        # Acquire connection from pool (pool_pre_ping validates before checkout)
        try:
            conn = self._engine.connect()
        except OperationalError as e:
            LogBuilder(logger).event(LogEvent.SQL_QUERY).failure(
                InfraErrorCode.NET_UNREACHABLE, e
            ).field(
                "db.label",
                self._label,
            ).msg("Failed to acquire connection").emit()
            raise SqlDaoException(
                InfraErrorCode.NET_UNREACHABLE,
                f"Connection unavailable for {self._label}",
                e,
            ) from e
        else:
            return conn

    def check_health(self) -> HealthStatus:
        """Perform health check with latency measurement.

        Returns:
            HealthStatus with status, latency, and error information

        Note:
            Manual timing required for HealthStatus.latency_ms return value.
            SQLQueryLogger also logs this query separately for observability.

        """
        # Initialize engine if needed
        if not self._initialized:
            try:
                self._initialize()
            except Exception as e:
                return HealthStatus(
                    label=self._label,
                    status="unhealthy",
                    latency_ms=None,
                    error=str(e),
                    critical=self._critical,
                )

        # Execute health check with manual timing (needed for return value)
        start = time.perf_counter()
        try:
            with self.get_connection() as conn:
                conn.execute(
                    text("SELECT 1")
                )  # Also logged by SQLQueryLogger event hooks
            latency_ms = (time.perf_counter() - start) * 1000
            return HealthStatus(
                label=self._label,
                status="healthy",
                latency_ms=latency_ms,
                error=None,
                critical=self._critical,
            )
        except Exception as e:
            return HealthStatus(
                label=self._label,
                status="unhealthy",
                latency_ms=None,
                error=str(e),
                critical=self._critical,
            )

    def get_pool_metrics(self) -> PoolMetrics:
        """Get connection pool metrics for this database label.

        Returns:
            PoolMetrics with pool statistics and host identifier

        Note:
            Returns zero metrics if engine not initialized.
            SQLite (SingletonThreadPool) has limited metrics: only pool_size and checked_out.
            Use ConnectionFactory.get_host_pool_summary() to aggregate across labels.

        """
        host_label = self._config.safe_host_label()

        # Return zero metrics if engine not created yet
        if not self._initialized or not self._engine:
            return PoolMetrics(
                host_label=host_label,
                label=self._label,
                pool_size=0,
                checked_out=0,
                checked_in=0,
                overflow=0,
                total=0,
            )

        # Extract pool metrics from SQLAlchemy engine
        # SQLite (SingletonThreadPool) has limited pool API - handle gracefully
        pool = self._engine.pool
        try:
            pool_size = pool.size()
            checked_out = pool.checkedout()
            checked_in = pool.checkedin()
            # SingletonThreadPool doesn't support overflow
            overflow = pool.overflow() if hasattr(pool, "overflow") else 0
            total = checked_out + checked_in + overflow
        except AttributeError:
            # Fallback for pools with minimal API (e.g., SingletonThreadPool)
            pool_size = (
                getattr(pool, "_pool", {}).get("size", 1)
                if hasattr(pool, "_pool")
                else 1
            )
            checked_out = 1 if pool._conn else 0  # noqa: SLF001
            checked_in = 0 if checked_out else 1
            overflow = 0
            total = 1

        return PoolMetrics(
            host_label=host_label,
            label=self._label,
            pool_size=pool_size,
            checked_out=checked_out,
            checked_in=checked_in,
            overflow=overflow,
            total=total,
        )

    def dispose(self) -> None:
        """Dispose engine and cleanup resources (idempotent)."""
        with self._lock:
            if self._engine:
                try:
                    self._engine.dispose()
                    LogBuilder(logger).event(LogEvent.SQL_CLOSE).success().field(
                        "db.label", self._label
                    ).msg(
                        "Database connection disposed",
                    ).emit()
                except Exception as e:
                    LogBuilder(logger).event(LogEvent.SQL_CLOSE).failure(
                        InfraErrorCode.UNKNOWN_FATAL, e
                    ).field(
                        "db.label",
                        self._label,
                    ).msg("Engine disposal failed (non-critical)").level(
                        logging.WARNING
                    ).emit()
                finally:
                    self._engine = None
                    self._initialized = False

    @property
    def label(self) -> str:
        """Get database label."""
        return self._label

    @property
    def critical(self) -> bool:
        """Get critical flag."""
        return self._critical

    @property
    def dialect(self) -> str:
        """Get SQL dialect name."""
        if self._engine:
            return self._engine.dialect.name
        return ""

    @property
    def database_url(self) -> str:
        """Get database connection URL (password redacted)."""
        if self._engine:
            return str(self._engine.url)
        return ""

    @property
    def supports_transactions(self) -> bool:
        """Check if database dialect supports transactions."""
        if self._engine:
            dialect_name = self._engine.dialect.name
            return dialect_name not in ("sqlite",)
        return True
