from collections.abc import Callable
from functools import wraps
from typing import Any

from sqlalchemy import text
from sqlalchemy.engine import Connection


class InjectConnection:
    """Decorator that injects SQLAlchemy connections into DAO methods.

    Supports multi-database routing via db_label parameter.
    Manages transactions automatically for write operations.

    Usage:
        @InjectConnection(is_write=True, db_label="prod-primary")
        def create_user(self, connection, username):
            return self.insert(connection, "INSERT INTO users (username) VALUES (?)", [username])

        @InjectConnection(is_write=False)  # Uses DAO's default_label
        def get_user(self, connection, user_id):
            return self.select(connection, "SELECT * FROM users WHERE id = ?", [user_id])
    """

    def __init__(
        self,
        *,
        is_write: bool = False,
        db_label: str | None = None,
        query_timeout: int | None = None,
    ):
        """Initialize the decorator.

        Args:
            is_write: If True, wraps in transaction. If False, no transaction.
            db_label: Database label (e.g., 'prod-primary'). If None, uses DAO's default_label.
            query_timeout: Override timeout in seconds for this method's queries.
                          Only applied to read operations (is_write=False).
        """
        self.is_write = is_write
        self.db_label = db_label
        self.query_timeout = query_timeout

        # Validate: timeout only for reads
        if self.query_timeout is not None and self.is_write:
            raise ValueError(
                "query_timeout cannot be used with is_write=True. "
                "Timeouts only apply to SELECT queries, not DML/stored procedures."
            )

    def __call__(self, func: Callable[..., Any]) -> Callable[..., Any]:
        @wraps(func)
        def wrapper(instance, *args, **kwargs):
            # Manual connection injection support (for testing)
            if args and isinstance(args[0], Connection):
                return func(instance, *args, **kwargs)

            # Get factory from DAO instance
            factory = getattr(instance, "factory", None)
            if not factory:
                msg = (
                    f"DAO instance must have 'factory' attribute. "
                    f"Ensure {instance.__class__.__name__}.__init__() sets self.factory"
                )
                raise AttributeError(msg)

            # Determine which label to use (explicit or DAO default)
            label = self.db_label
            if label is None:
                label = getattr(instance, "default_label", None)
                if label is None:
                    msg = f"No db_label specified and {instance.__class__.__name__} has no default_label attribute"
                    raise AttributeError(msg)

            # Get DatabaseConnection from factory
            db_conn = factory.get_database(label)

            # Acquire connection and manage transaction lifecycle
            with db_conn.get_connection() as conn:
                if self.is_write:
                    # Write operations: wrap in transaction
                    with conn.begin():
                        return func(instance, conn, *args, **kwargs)
                else:
                    # Read operations: apply READ UNCOMMITTED isolation (NOLOCK)
                    # This prevents shared locks and allows dirty reads for performance
                    read_conn = conn.execution_options(
                        isolation_level="READ UNCOMMITTED"
                    )

                    # Apply query timeout if specified
                    if self.query_timeout is not None:
                        # Set dialect-specific timeout
                        dialect = db_conn.dialect
                        if dialect == "postgresql":
                            read_conn.execute(
                                text(
                                    f"SET LOCAL statement_timeout = '{self.query_timeout * 1000}'"
                                )
                            )
                        elif dialect == "mysql":
                            read_conn.execute(
                                text(
                                    f"SET SESSION MAX_EXECUTION_TIME = {self.query_timeout * 1000}"
                                )
                            )
                        # MSSQL: Relies on engine-level timeout from connect_args

                    return func(instance, read_conn, *args, **kwargs)

        return wrapper
