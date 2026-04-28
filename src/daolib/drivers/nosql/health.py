"""Health check types for NoSQL (MongoDB) connectors."""

from pydantic import BaseModel, Field


class MongoHealthStatus(BaseModel):
    """Health check result for the MongoDB connection.

    Attributes:
        status: ``"healthy"``, ``"unhealthy"``, or ``"uninitialized"``
        latency_ms: Ping round-trip time in milliseconds (``None`` if not healthy)
        error: Error message when unhealthy (``None`` when healthy)
        host: Log-safe host identifier from config (empty if not yet configured)
        database: Target database name (empty if not yet configured)

    """

    status: str = Field(..., description="'healthy', 'unhealthy', or 'uninitialized'")
    latency_ms: float | None = Field(None, description="Ping latency in milliseconds")
    error: str | None = Field(None, description="Error message if unhealthy")
    host: str = Field(default="", description="Log-safe host identifier")
    database: str = Field(default="", description="Target database name")

    @property
    def is_healthy(self) -> bool:
        """True only when status is 'healthy'."""
        return self.status == "healthy"
