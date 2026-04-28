import contextlib
import hashlib
import logging
import time

import sqlalchemy
from sqlalchemy import Engine, event, text
from sqlalchemy.exc import (
    DatabaseError,
    InvalidRequestError,
    OperationalError,
    SQLAlchemyError,
)

from daolib.constants import InfraErrorCode, LogEvent
from daolib.drivers.sql.config import AbstractDBDriver, DbConnectionEntry
from daolib.logger import LogBuilder

# SDKs MUST use __name__ (Section 2.2)
logger = logging.getLogger(__name__)


class SQLQueryLogger:
    """
    SQLAlchemy Event Listener for query-level logging.

    Logs sql.query events with statement hashing (Section 6.2.4).

    Usage:
        Registers on Engine pool to track:
        - Query execution start (before_cursor_execute)
        - Query execution completion (after_cursor_execute)
        - Query failures (handle_error)

    Architecture:
        - Tracks start times using context/statement key
        - Hashes SQL statements to avoid logging sensitive data
        - Emits structured logs with duration_ms and db.context
        - Uses DEBUG level for successful queries (Section 8)
        - Uses ERROR level for failed queries
    """

    def __init__(
        self,
        logger: logging.Logger,
        database: str,
        host_label: str,
        role: str,
    ) -> None:
        """
        Initialize query logger with database context.

        Args:
            logger: Logger instance for emitting logs
            database: Database name
            host_label: Safe host identifier (from config.safe_host_label())
            role: Database role (primary or replica)

        Note:
            db_system is extracted dynamically from context.dialect.name during
            event execution (single source of truth). Query start times are stored
            on ExecutionContext objects for thread-safe concurrent query handling.

        """
        # Store context fields for log events
        self.logger = logger
        self.database = database
        self.host_label = host_label
        self.role = role

        # self.query_start_time = None  # ❌ DANGER!
        # Timeline:
        # T=0ms:  Query A starts → self.query_start_time = 100.0
        # T=5ms:  Query B starts → self.query_start_time = 105.0 (OVERWRITES A's value!)
        # T=10ms: Query A ends   → uses 105.0 instead of 100.0   (WRONG DURATION!)
        # T=15ms: Query B ends   → uses 105.0  ``

    def before_cursor_execute(
        self,
        _conn: object,
        _cursor: object,
        _statement: str,
        _parameters: object,
        context: object,
        _executemany: bool,  # noqa: FBT001
    ) -> None:
        """
        SQLAlchemy event hook that fires before SQL statement execution.

        Args:
            conn: Database connection
            cursor: DB-API cursor
            statement: SQL statement string
            parameters: Bind parameters
            context: ExecutionContext object
            executemany: Boolean indicating batch execution

        Note:
            Captures query start time on context object for thread-safe duration
            tracking. No logging occurs at this stage.

        """
        context._query_start_time = time.perf_counter()  # noqa: SLF001

    def _get_operation(self, context: object) -> str:
        """
        Extract operation type from ExecutionContext flags.

        Args:
            context: ExecutionContext object

        Returns:
            Operation type (INSERT, UPDATE, DELETE, SELECT, OTHER)

        Note:
            Uses context built-in flags instead of string parsing for reliability.
            Handles multi-line statements, comments, and CTEs correctly.
            SQLite ExecutionContext doesn't have isselect, so we check it last.

        """
        if context.isinsert:
            return "INSERT"
        if context.isupdate:
            return "UPDATE"
        if context.isdelete:
            return "DELETE"
        # SQLite ExecutionContext doesn't have isselect attribute
        # Check if it's a SELECT by checking if it's not a write operation
        if hasattr(context, "isselect") and context.isselect:
            return "SELECT"
        # Fallback: check statement string for SELECT
        if context.statement and context.statement.strip().upper().startswith("SELECT"):
            return "SELECT"
        # DDL, CALL, PRAGMA, or other non-CRUD
        return "OTHER"

    def after_cursor_execute(
        self,
        _conn: object,
        _cursor: object,
        statement: str,
        parameters: object,
        context: object,
        executemany: bool,  # noqa: FBT001
    ) -> None:
        """
        SQLAlchemy event hook that fires after successful SQL statement execution.

        Args:
            conn: Database connection
            cursor: DB-API cursor
            statement: SQL statement string (raw SQL with placeholders)
            parameters: Bind parameters (NEVER log these - may contain PII)
            context: ExecutionContext object
            executemany: Boolean indicating batch execution

        Note:
            Logs query with DEBUG level, hashed statement (privacy), duration,
            operation type, and parameter count. Uses LogEvent.SQL_QUERY.

        """
        # Calculate duration
        start = getattr(context, "_query_start_time", None)
        duration_ms = 0.0
        if start is not None:
            duration_ms = (time.perf_counter() - start) * 1000

        # Generate statement hash for privacy (defensive: handle None statement)
        stmt_hash = hashlib.sha256((statement or "").encode()).hexdigest()[:16]

        # Extract operation type using context flags
        operation = self._get_operation(context)

        # Extract db_system from context.dialect.name
        db_system = context.dialect.name

        # Build and emit log using LogBuilder
        LogBuilder(logger).event(LogEvent.SQL_QUERY).success().msg(
            f"Query: {operation}",
        ).duration_ms(
            duration_ms,
        ).db_context(
            system=db_system,
            database=self.database,
            host=self.host_label,
            role=self.role,
        ).field(
            "db.statement_hash",
            stmt_hash,
        ).field("db.operation", operation).field(
            "db.param_count",
            len(parameters) if parameters else 0,
        ).field(
            "db.executemany",
            executemany,
        ).level(logging.DEBUG).emit()

    def handle_error(self, exception_context: object) -> None:
        """
        SQLAlchemy event hook that fires when query execution fails.

        Args:
            exception_context: ExceptionContext object containing exception details,
                failed statement, parameters, and execution context

        Note:
            Logs query failure with ERROR level, hashed statement, duration (if available),
            mapped InfraErrorCode, and parameter count. Uses LogEvent.SQL_QUERY with
            .failure() for automatic error schema population.

        """
        # Extract exception details
        exec_ctx = exception_context.execution_context

        # Calculate duration if start time was captured
        start = getattr(exec_ctx, "_query_start_time", None)
        duration_ms = 0.0
        if start is not None:
            duration_ms = (time.perf_counter() - start) * 1000

        # Hash statement for privacy (defensive: handle None statement)
        statement = exception_context.statement
        stmt_hash = hashlib.sha256((statement or "").encode()).hexdigest()[:16]

        # Extract operation type using context flags
        operation = self._get_operation(exec_ctx)

        # Extract db_system from context.dialect.name
        db_system = exec_ctx.dialect.name

        # Map exception to error code
        exc = exception_context.original_exception
        error_code = InfraErrorCode.UNKNOWN_FATAL
        if isinstance(exc, OperationalError):
            error_code = InfraErrorCode.NET_UNREACHABLE
        elif isinstance(exc, DatabaseError):
            error_code = InfraErrorCode.QUERY_SYNTAX
        elif isinstance(exc, InvalidRequestError):
            error_code = InfraErrorCode.CONF_INVALID

        # Extract parameters safely (count only, never values)
        parameters = exception_context.parameters

        # Build and emit error log
        LogBuilder(logger).event(LogEvent.SQL_QUERY).failure(error_code, exc).msg(
            f"Query failed: {operation}",
        ).duration_ms(duration_ms).db_context(
            system=db_system,
            database=self.database,
            host=self.host_label,
            role=self.role,
        ).field("db.statement_hash", stmt_hash).field("db.operation", operation).field(
            "db.param_count",
            len(parameters) if parameters else 0,
        ).emit()


class SQLDriver(AbstractDBDriver):
    """
    The Mechanic: Knows how to speak 'SQLAlchemy' and create engines.

    Does not manage global state (DatabaseConnection does that).

    Responsibilities:
        - Create single SQLAlchemy engine from DbConnectionEntry config
        - Register query logging listeners
        - Validate connectivity with test queries
        - Log lifecycle events (SQL_INIT, SQL_POOL_READY, SQL_CLOSE)
        - Map SQLAlchemy exceptions to InfraErrorCode taxonomy

    Design Pattern:
        - Single-engine per instance (simplified from dual-engine v1.x)
        - Role extracted from label for logging context
        - Passive logging (no handler configuration)
        - Fail-fast initialization
        - Clean separation: config -> driver -> connection
    """

    def __init__(
        self,
        config: DbConnectionEntry,
        label: str,
        *,
        enable_query_logging: bool = True,
    ) -> None:
        """
        Initialize SQL driver with single database config.

        Args:
            config: Database configuration (connection params, pool settings)
            label: Database label in {env}-{role} format (e.g., 'prod-primary')
            enable_query_logging: Enable per-query logging with SQLQueryLogger

        Note:
            Engine is not created until connect() is called (lazy initialization).
            Role is extracted from label for logging context.

        """
        # Store configuration
        self.config = config
        self.label = label

        # Extract role from label for logging (format: {env}-{role})
        self.role = label.split("-")[-1] if "-" in label else "unknown"

        # Initialize engine state (None until connect() called)
        self.engine: Engine | None = None

        # Query logging setup
        self._enable_query_logging = enable_query_logging
        self._query_logger: SQLQueryLogger | None = None

    def connect(self) -> Engine:  # noqa: C901, PLR0912, PLR0915
        """
        Create SQLAlchemy engine with fail-fast validation and logging.

        Returns:
            Engine: SQLAlchemy engine instance

        Raises:
            SqlDaoException: On connection/configuration errors with InfraErrorCode

        """
        # Idempotency check
        if self.engine is not None:
            return self.engine

        engine = None

        try:
            # Build connection URI
            uri = self.config.connection_string
            # Always append query params (includes ODBC driver for MSSQL + SSL params when enabled)
            query_params = self.config.build_ssl_query_params()
            if query_params:
                uri += query_params

            start_time = time.perf_counter()

            # Create engine with database-specific parameters
            # SQLite uses SingletonThreadPool which doesn't support max_overflow, pool_recycle, pool_timeout
            engine_kwargs = {
                "pool_pre_ping": self.config.pool_pre_ping,
            }

            if self.config.system.lower() == "sqlite":
                # SQLite with SingletonThreadPool: only pool_size supported
                engine_kwargs["pool_size"] = self.config.pool_size
            else:
                # Network databases: full pool configuration
                engine_kwargs.update(
                    {
                        "pool_size": self.config.pool_size,
                        "max_overflow": self.config.max_overflow,
                        "pool_recycle": self.config.pool_recycle,
                        "pool_timeout": self.config.pool_timeout,
                    },
                )

            engine = sqlalchemy.create_engine(uri, **engine_kwargs)

            duration_ms = (time.perf_counter() - start_time) * 1000

            # Register query logger if enabled
            if self._enable_query_logging:
                self._query_logger = SQLQueryLogger(
                    logger,
                    database=self.config.database,
                    host_label=self.config.safe_host_label(),
                    role=self.role,
                )
                self._register_query_logger(engine, self._query_logger)

                builder = (
                    LogBuilder(logger)
                    .event(LogEvent.SQL_INIT)
                    .success()
                    .msg(f"SQL engine initialized ({self.label})")
                    .duration_ms(duration_ms)
                    .db_context(
                        system=self.config.system,
                        database=self.config.database,
                        host=self.config.safe_host_label(),
                        role=self.role,
                    )
                )
                self._add_pool_fields(builder, self.config).level(logging.DEBUG).emit()

            # Fail-fast connectivity validation
            ping_start = time.perf_counter()
            with engine.connect() as conn:
                conn.execute(text("SELECT 1"))
            ping_duration_ms = (time.perf_counter() - ping_start) * 1000

            LogBuilder(logger).event(LogEvent.SQL_PING).success().msg(
                f"SQL engine connectivity verified ({self.label})",
            ).duration_ms(ping_duration_ms).db_context(
                system=self.config.system,
                database=self.config.database,
                host=self.config.safe_host_label(),
                role=self.role,
            ).level(logging.INFO).emit()

            # Pool ready event
            total_duration = (time.perf_counter() - start_time) * 1000
            builder = (
                LogBuilder(logger)
                .event(LogEvent.SQL_POOL_READY)
                .success()
                .msg(f"SQL engine pool is ready ({self.label})")
                .duration_ms(total_duration)
                .db_context(
                    system=self.config.system,
                    database=self.config.database,
                    host=self.config.safe_host_label(),
                    role=self.role,
                )
            )
            self._add_pool_fields(builder, self.config).level(logging.INFO).emit()

            # Commit state
            self.engine = engine

        except InvalidRequestError as e:
            # Invalid connection string or pool parameters
            error_code = InfraErrorCode.CONF_INVALID
            self._log_connection_error(error_code, e)
            self._cleanup_engine(engine)
            raise

        except OperationalError as e:
            # Map operational errors based on message content
            error_msg = str(e).lower()
            if "timeout" in error_msg or "timed out" in error_msg:
                error_code = InfraErrorCode.NET_TIMEOUT
            elif "auth" in error_msg or "password" in error_msg or "login" in error_msg:
                error_code = InfraErrorCode.AUTH_FAILURE
            else:
                error_code = InfraErrorCode.NET_UNREACHABLE

            self._log_connection_error(error_code, e)
            self._cleanup_engine(engine)
            raise

        except DatabaseError as e:
            # General database errors
            error_code = InfraErrorCode.QUERY_SYNTAX
            self._log_connection_error(error_code, e)
            self._cleanup_engine(engine)
            raise

        except SQLAlchemyError as e:
            # Generic SQLAlchemy errors
            error_code = InfraErrorCode.UNKNOWN_FATAL
            self._log_connection_error(error_code, e)
            self._cleanup_engine(engine)
            raise

        else:
            return self.engine

    def _add_pool_fields(
        self,
        builder: "LogBuilder",
        config: DbConnectionEntry,
    ) -> "LogBuilder":
        """
        Add pool configuration fields to LogBuilder (database-aware).

        Args:
            builder: LogBuilder instance for fluent API chaining
            config: DbConnectionEntry with pool configuration

        Returns:
            Same LogBuilder instance for continued chaining

        Note:
            SQLite (SingletonThreadPool) only logs pool_size.
            Network databases log full pool configuration.

        """
        # All databases have pool_size and pre_ping
        builder.field("db.pool.size", config.pool_size).field(
            "db.pool.pre_ping",
            config.pool_pre_ping,
        ).field(
            "db.ssl.enabled",
            config.use_ssl,
        )

        # Network databases: add overflow, recycle, timeout
        if config.system.lower() != "sqlite":
            builder.field("db.pool.max_overflow", config.max_overflow).field(
                "db.pool.recycle_s",
                config.pool_recycle,
            ).field("db.pool.timeout_s", config.pool_timeout)

        return builder

    def _log_connection_error(self, error_code: InfraErrorCode, exc: Exception) -> None:
        """
        Log connection failure with error details.

        Args:
            error_code: InfraErrorCode enum (CONF_INVALID, NET_TIMEOUT, etc.)
            exc: Caught exception

        Note:
            Centralized error logging for all exception handlers in connect().
            Uses LogBuilder.failure() to auto-populate error schema (code, type,
            message, stack_trace).

        """
        LogBuilder(logger).event(LogEvent.SQL_INIT).failure(error_code, exc).msg(
            f"SQL engine initialization failed ({self.label})",
        ).db_context(
            system=self.config.system,
            database=self.config.database,
            host=self.config.safe_host_label(),
            role=self.role,
        ).emit()

    def _cleanup_engine(self, engine: Engine | None) -> None:
        """
        Cleanup partially created engine on failure.

        Args:
            engine: Engine instance (may be None or initialized)

        Note:
            Prevents resource leaks when connect() fails mid-initialization.
            Best-effort disposal (never raises exceptions). Silently catches
            dispose() failures since cleanup code must not mask original errors.

        """
        if engine is not None:
            with contextlib.suppress(Exception):
                engine.dispose()

    def disconnect(self) -> None:
        """
        Close engine connection safely and log SQL_CLOSE event.

        Note:
            Never raises exceptions (cleanup method). Always sets state to None
            even if dispose() fails. Logs success/failure.

        """
        if self.engine is not None:
            try:
                self.engine.dispose()
                LogBuilder(logger).event(LogEvent.SQL_CLOSE).success().msg(
                    f"SQL engine closed ({self.label})",
                ).db_context(
                    system=self.config.system,
                    database=self.config.database,
                    host=self.config.safe_host_label(),
                    role=self.role,
                ).level(logging.INFO).emit()
            except Exception as e:  # noqa: BLE001
                LogBuilder(logger).event(LogEvent.SQL_CLOSE).failure(
                    InfraErrorCode.UNKNOWN_FATAL,
                    e,
                ).msg(
                    f"SQL engine close failed ({self.label})",
                ).db_context(
                    system=self.config.system,
                    database=self.config.database,
                    host=self.config.safe_host_label(),
                    role=self.role,
                ).emit()
            finally:
                self.engine = None

        # Clear state
        self._query_logger = None

    def _register_query_logger(
        self,
        engine: Engine,
        query_logger: SQLQueryLogger,
    ) -> None:
        """
        Register SQLQueryLogger event listeners on engine.

        Args:
            engine: SQLAlchemy Engine instance
            query_logger: SQLQueryLogger instance with event methods

        Note:
            Hooks SQLQueryLogger methods into SQLAlchemy's event system for automatic
            query logging. Registers three separate events (before_cursor_execute,
            after_cursor_execute, handle_error). Same ExecutionContext object is
            passed to all three hooks for duration tracking.

        """
        event.listen(
            engine,
            "before_cursor_execute",
            query_logger.before_cursor_execute,
        )
        event.listen(engine, "after_cursor_execute", query_logger.after_cursor_execute)
        event.listen(engine, "handle_error", query_logger.handle_error)
