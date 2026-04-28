from pydantic import BaseModel, Field, model_validator

from daolib.constants import DatabaseRole, Environment
from daolib.drivers.sql.config import (
    MAX_DB_NUMBER,
    MIN_DB_NUMBER,
    DbConnectionEntry,
)

# Label format constants
LABEL_PARTS_LEGACY = 2  # {env}-{role}
LABEL_PARTS_MULTI_DB = 3  # {env}-{number}-{role}


class DatabaseConfig(BaseModel):
    """
    Configuration for a single labeled database engine.

    Label format (supports both):
        - Legacy: {env}-{role} (e.g., 'dev-primary', 'prod-secondary')
        - Multi-DB: {env}-{number}-{role} (e.g., 'dev-1-primary', 'dev-2-secondary')

    Where:
        - env: 'prod', 'dev', 'staging' (or aliases like 'production', 'development')
        - number: Optional numeric identifier (1-99) for multiple databases per environment
        - role: 'primary' (read/write), 'secondary' (read-only), or aliases

    Attributes:
        label: Unique database identifier
        config: Connection parameters and pool settings
        critical: If True, failure triggers unhealthy status; if False, degraded status

    """

    label: str = Field(
        ...,
        description="Database label in {env}-{number}-{role} or {env}-{role} format",
    )
    config: DbConnectionEntry = Field(..., description="Database connection parameters")
    critical: bool = Field(default=True, description="Whether failure is critical")

    @model_validator(mode="after")
    def validate_and_split_label(self) -> "DatabaseConfig":
        """
        Validate label format and extract environment, number (optional), and role components.

        Supports both formats:
        - Legacy: {env}-{role} (e.g., 'dev-primary')
        - New: {env}-{number}-{role} (e.g., 'dev-1-primary')

        Raises:
            ValueError: If label format is invalid or number is not numeric

        """
        # Split label into components
        parts = self.label.split("-")

        # Validate component count (2 or 3 parts allowed)
        if len(parts) == LABEL_PARTS_LEGACY:
            # Legacy format: {env}-{role}
            env_part, role_part = parts[0], parts[1]
            db_number = None
        elif len(parts) == LABEL_PARTS_MULTI_DB:
            # New format: {env}-{number}-{role}
            env_part, number_part, role_part = parts[0], parts[1], parts[2]

            # Validate that middle component is a number
            if not number_part.isdigit():
                msg = f"Invalid label format '{self.label}'. Second component must be numeric in {{env}}-{{number}}-{{role}} format"
                raise ValueError(msg)

            db_number = int(number_part)

            # Validate number range
            if db_number < MIN_DB_NUMBER or db_number > MAX_DB_NUMBER:
                msg = f"Invalid database number '{db_number}' in label '{self.label}'. Must be between {MIN_DB_NUMBER} and {MAX_DB_NUMBER}"
                raise ValueError(msg)
        else:
            msg = f"Invalid label format '{self.label}'. Expected format: {{env}}-{{role}} or {{env}}-{{number}}-{{role}}"
            raise ValueError(msg)

        # Validate and normalize environment using enum
        try:
            normalized_env = Environment.normalize(env_part).value
        except ValueError as e:
            msg = f"Invalid environment in label '{self.label}'"
            raise ValueError(msg) from e

        # Validate and normalize database role using enum
        try:
            normalized_role = DatabaseRole.normalize(role_part).value
        except ValueError as e:
            msg = f"Invalid database role in label '{self.label}'"
            raise ValueError(msg) from e

        # Store extracted and normalized components
        self._env = normalized_env
        self._role = normalized_role
        self._db_number = db_number

        return self

    @property
    def env(self) -> str:
        """Extract environment from label."""
        return self._env

    @property
    def role(self) -> str:
        """Extract database role from label."""
        return self._role

    @property
    def db_number(self) -> int | None:
        """Extract database number from label (None for legacy format)."""
        return self._db_number

    @property
    def is_primary(self) -> bool:
        """Check if this is a primary (read/write) database."""
        return self.role == "primary"

    @property
    def is_secondary(self) -> bool:
        """Check if this is a secondary (read-only) database."""
        return self.role == "secondary"
