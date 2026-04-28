"""Centralized database connection management with instance-based registry."""

import logging
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Any

from daolib.drivers.sql.database_config import DatabaseConfig
from daolib.drivers.sql.database_connection import (
    DatabaseConnection,
    PoolMetrics,
)


logger = logging.getLogger(__name__)


class ConnectionFactory:
    """Instance-based factory for managing multiple database connections.

    Design: Instance-based registry (not singleton) for dependency injection and test isolation.
    Manages up to ~20 database engines (primary/secondary across multiple environments).

    Usage:
        factory = ConnectionFactory()
        factory.register_database(DatabaseConfig(label="prod-primary", config=..., critical=True))
        db_conn = factory.get_database("prod-primary")
        with db_conn.get_connection() as conn:
            conn.execute(text("SELECT * FROM users"))
    """

    def __init__(self) -> None:
        """Initialize empty factory (no databases registered yet)."""
        # Instance-level registry (empty until register_database() calls)
        self._databases: dict[str, DatabaseConnection] = {}
        logger.info("ConnectionFactory initialized (0 databases registered)")

    def register_database(self, config: DatabaseConfig) -> None:
        """Register a new database connection.

        Args:
            config: DatabaseConfig with label, DbConnectionEntry, and critical flag

        Raises:
            ValueError: If label already registered

        """
        # Check for duplicate labels
        if config.label in self._databases:
            msg = f"Database '{config.label}' already registered."
            raise ValueError(msg)

        # Create DatabaseConnection instance (engine created lazily on first use)
        db_conn = DatabaseConnection(
            label=config.label, config=config.config, critical=config.critical
        )

        # Store in registry
        self._databases[config.label] = db_conn

        # Log registration
        logger.info(
            "Registered database '%s' (critical=%s, total=%d)",
            config.label,
            config.critical,
            len(self._databases),
        )

    def get_database(self, label: str) -> DatabaseConnection:
        """Get database connection by label.

        Args:
            label: Database label (e.g., 'prod-primary', 'dev-secondary')

        Returns:
            DatabaseConnection instance

        Raises:
            KeyError: If label not registered

        """
        if label not in self._databases:
            msg = f"Database '{label}' not registered. Available: {list(self._databases.keys())}"
            raise KeyError(msg)
        return self._databases[label]

    def unregister_database(self, label: str) -> None:
        """Unregister and dispose a database connection.

        Args:
            label: Database label to remove

        Raises:
            KeyError: If label not registered

        """
        if label not in self._databases:
            msg = f"Database '{label}' not registered. Available: {list(self._databases.keys())}"
            raise KeyError(msg)

        # Dispose engine then remove from registry
        self._databases[label].dispose()
        del self._databases[label]
        logger.info(
            "Unregistered database '%s' (remaining=%d)",
            label,
            len(self._databases) - 1,
        )

    def dispose_all(self) -> None:
        """Gracefully dispose all registered databases (idempotent)."""
        # Collect disposal errors (best-effort cleanup requires try-except per connection)
        errors = []
        for label, db_conn in self._databases.items():
            try:
                db_conn.dispose()
            except Exception as e:
                errors.append((label, e))

        # Log failures after loop completes
        for label, error in errors:
            logger.warning("Error disposing '%s': %s", label, error)

        # Clear registry
        self._databases.clear()
        logger.info("All database connections disposed")

    def get_all_metrics(self) -> dict[str, PoolMetrics]:
        """Get pool metrics for all registered databases.

        Returns:
            dict mapping label → PoolMetrics

        """
        return {
            label: db_conn.get_pool_metrics()
            for label, db_conn in self._databases.items()
        }

    def get_host_pool_summary(self, host_label: str) -> dict[str, Any]:
        """Aggregate pool metrics for all labels pointing to same DB instance.

        Args:
            host_label: Database host identifier (e.g., 'db.prod.com:5432')

        Returns:
            dict with aggregated metrics:
                {
                    "host": "db.prod.com:5432",
                    "labels": ["prod-primary", "prod-secondary"],
                    "total_pool_size": 20,
                    "total_checked_out": 5,
                    "total_checked_in": 13,
                    "total_overflow": 2,
                    "total_connections": 20
                }

        Note:
            Reveals actual DB instance load when multiple labels share same host.
            Use for capacity planning and preventing connection pool exhaustion.

        """
        # Collect metrics for all labels
        all_metrics = self.get_all_metrics()

        # Filter by host_label
        host_metrics = [m for m in all_metrics.values() if m.host_label == host_label]

        if not host_metrics:
            return {
                "host": host_label,
                "labels": [],
                "total_pool_size": 0,
                "total_checked_out": 0,
                "total_checked_in": 0,
                "total_overflow": 0,
                "total_connections": 0,
            }

        # Aggregate metrics across all labels for this host
        return {
            "host": host_label,
            "labels": [m.label for m in host_metrics],
            "total_pool_size": sum(m.pool_size for m in host_metrics),
            "total_checked_out": sum(m.checked_out for m in host_metrics),
            "total_checked_in": sum(m.checked_in for m in host_metrics),
            "total_overflow": sum(m.overflow for m in host_metrics),
            "total_connections": sum(m.total for m in host_metrics),
        }

    def health_check(self, timeout: float = 5.0) -> dict[str, Any]:
        """Perform health check across all registered databases.

        Args:
            timeout: Timeout per database check (seconds)

        Returns:
            dict with overall status and per-database results

        Note:
            Status logic: critical DB unhealthy → "unhealthy",
            only non-critical unhealthy → "degraded", else "healthy".

        """
        results = {}

        # Execute health checks in parallel
        with ThreadPoolExecutor(max_workers=len(self._databases)) as executor:
            futures = {
                executor.submit(db_conn.check_health): label
                for label, db_conn in self._databases.items()
            }

            # Use as_completed without timeout, handle timeouts per-future
            for future in as_completed(futures):
                label = futures[future]
                try:
                    # Apply timeout per-future (not for entire iteration)
                    health = future.result(timeout=timeout)
                    results[label] = {
                        "status": health.status,
                        "latency_ms": health.latency_ms,
                        "error": health.error,
                        "critical": health.critical,
                    }
                except TimeoutError:
                    # Database health check timed out
                    db_conn = self._databases[label]
                    results[label] = {
                        "status": "unhealthy",
                        "latency_ms": None,
                        "error": f"Health check timed out after {timeout}s",
                        "critical": db_conn.critical,
                    }
                except Exception as e:
                    db_conn = self._databases[label]
                    results[label] = {
                        "status": "unhealthy",
                        "latency_ms": None,
                        "error": str(e),
                        "critical": db_conn.critical,
                    }

        # Compute overall status based on critical flag
        overall_status = "healthy"
        for result in results.values():
            if result["status"] == "unhealthy":
                if result["critical"]:
                    overall_status = "unhealthy"
                    break  # Critical database down → immediately unhealthy
                if overall_status == "healthy":
                    overall_status = "degraded"  # Non-critical down → degraded

        return {"status": overall_status, "databases": results}

    def list_databases(self) -> list[str]:
        """List all registered database labels."""
        return list(self._databases.keys())

    def __len__(self) -> int:
        """Get count of registered databases."""
        return len(self._databases)
