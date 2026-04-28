"""Configuration module for NoSQL Database Connectivity.

Encapsulates credentials, connection parameters, and URI generation.
"""

import logging
from abc import ABC, abstractmethod
from urllib.parse import quote_plus

from motor.motor_asyncio import AsyncIOMotorClient
from pydantic import BaseModel, Field, model_validator


logger = logging.getLogger(__name__)

_DEFAULT_MONGO_PORT = 27017
_MAX_PORT = 65535
_MAX_POOL_SIZE = 500  # Motor/PyMongo practical ceiling


class NoSQLConnectionEntry(BaseModel):
    """Validated data carrier for MongoDB connection parameters.

    Decouples configuration loading (YAML/Env) from Driver usage.

    Validation rules:
    - ``host`` and ``database`` must be non-empty strings
    - ``port`` must be 1-65535 (ignored in URI when ``use_srv=True``)
    - ``min_pool_size`` must be > 0 and <= ``max_pool_size``
    - ``max_pool_size`` must be > 0
    - ``server_selection_timeout_ms`` must be > 0
    - Either both ``username`` and ``password`` are provided, or neither
      (passwordless auth for local dev / auth-disabled clusters)
    """

    username: str = ""
    password: str = ""
    host: str
    database: str
    port: int = Field(default=_DEFAULT_MONGO_PORT, ge=1, le=_MAX_PORT)

    # Pooling & Timeouts
    min_pool_size: int = Field(
        default=10, gt=0, description="Motor pool minimum connections"
    )
    max_pool_size: int = Field(
        default=50, gt=0, description="Motor pool maximum connections"
    )
    server_selection_timeout_ms: int = Field(
        default=5000,
        gt=0,
        description="Timeout before ServerSelectionTimeoutError (ms)",
    )

    # Advanced Options
    use_srv: bool = False  # True → mongodb+srv:// (Atlas)
    use_ssl: bool = False  # True → TLS enabled

    @model_validator(mode="after")
    def validate_host_and_database(self) -> "NoSQLConnectionEntry":
        """Ensure host and database are non-empty."""
        if not self.host or not self.host.strip():
            raise ValueError("'host' must be a non-empty string")
        if not self.database or not self.database.strip():
            raise ValueError("'database' must be a non-empty string")
        return self

    @model_validator(mode="after")
    def validate_credentials_coherence(self) -> "NoSQLConnectionEntry":
        """Ensure username and password are either both set or both empty.

        Allows passwordless auth for local/dev clusters with auth disabled.
        """
        has_user = bool(self.username)
        has_pass = bool(self.password)
        if has_user != has_pass:
            user_state = "set" if has_user else "empty"
            pass_state = "set" if has_pass else "empty"
            msg = (
                f"Credentials must be fully provided or fully omitted. "
                f"Got username={user_state}, password={pass_state}."
            )
            raise ValueError(msg)
        return self

    @model_validator(mode="after")
    def validate_pool_coherence(self) -> "NoSQLConnectionEntry":
        """Ensure min_pool_size <= max_pool_size and warn on large pools."""
        if self.min_pool_size > self.max_pool_size:
            msg = (
                f"min_pool_size ({self.min_pool_size}) must be <= "
                f"max_pool_size ({self.max_pool_size})"
            )
            raise ValueError(msg)
        if self.max_pool_size > _MAX_POOL_SIZE:
            logger.warning(
                "Large max_pool_size (%d) detected. This may exhaust MongoDB server connections.",
                self.max_pool_size,
            )
        return self

    @model_validator(mode="after")
    def validate_srv_port(self) -> "NoSQLConnectionEntry":
        """Warn when a non-default port is set alongside use_srv=True.

        SRV records override the port — an explicit port is silently ignored
        by the driver, which can be confusing.
        """
        if self.use_srv and self.port != _DEFAULT_MONGO_PORT:
            logger.warning(
                "port=%d is ignored when use_srv=True. "
                "SRV DNS records determine the port.",
                self.port,
            )
        return self

    @property
    def connection_string(self) -> str:
        """Build a MongoDB URI with safe URL-encoded credentials.

        Centralizes logic to avoid the 'Double URI' anti-pattern.
        Never log this value — use ``safe_host_label`` instead.

        Returns:
            ``mongodb+srv://user:pass@host`` (SRV) or
            ``mongodb://user:pass@host:port`` (standard)

        """
        scheme = "mongodb+srv" if self.use_srv else "mongodb"

        auth_part = ""
        if self.username and self.password:
            # SAFETY: URL-encode to handle special chars (@, :, /)
            safe_user = quote_plus(self.username)
            safe_pass = quote_plus(self.password)
            auth_part = f"{safe_user}:{safe_pass}@"

        host_part = self.host if self.use_srv else f"{self.host}:{self.port}"
        return f"{scheme}://{auth_part}{host_part}"

    @property
    def safe_host_label(self) -> str:
        """Log-safe host identifier — no credentials, compliant with §9.2.

        Returns:
            ``"host.example.com"`` or ``"host.example.com (srv)"``

        """
        suffix = " (srv)" if self.use_srv else ""
        return f"{self.host}{suffix}"

    def __repr__(self) -> str:
        """SECURITY: Password is always redacted."""
        return (
            f"NoSQLConnectionEntry("
            f"host='{self.safe_host_label}', "
            f"db='{self.database}', "
            f"user='{self.username}', "
            f"ssl={self.use_ssl}, "
            f"pool={self.min_pool_size}-{self.max_pool_size})"
        )


class AbstractDBDriver(ABC):
    @abstractmethod
    def connect(self) -> AsyncIOMotorClient: ...

    @abstractmethod
    def disconnect(self) -> None: ...
