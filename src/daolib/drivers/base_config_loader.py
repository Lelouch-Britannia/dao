"""Abstract base for all config loaders.

Provides shared file-reading utilities (YAML, JSON) that both SQL and
NoSQL config loaders inherit.

Extending for a new format:
    1. Add a ``_read_<format>`` static method here
    2. Call it from the concrete loader's ``load_from_<format>`` method

Extending for a new database family:
    1. Subclass ``AbstractConfigLoader``
    2. Implement ``load(data, ...)`` for that family's config structure
"""

import json
import logging
from pathlib import Path
from typing import Any

import yaml


logger = logging.getLogger(__name__)


class AbstractConfigLoader:
    """Base class for database config loaders.

    Subclasses implement ``load()`` for their specific config structure
    (SQL labels map vs NoSQL single-entry). File reading is shared here.
    """

    # ------------------------------------------------------------------ #
    # File readers — format-agnostic, reusable by all subclasses          #
    # ------------------------------------------------------------------ #

    @staticmethod
    def _read_yaml(config_path: str | Path) -> dict[str, Any]:
        """Read and parse a YAML config file.

        Args:
            config_path: Path to the YAML file.

        Returns:
            Parsed content as a dict.

        Raises:
            FileNotFoundError: If the file does not exist.
            ValueError: If the file is empty or not valid YAML.

        """
        path = Path(config_path)
        if not path.exists():
            msg = f"Config file not found: {path}"
            raise FileNotFoundError(msg)

        with path.open() as f:
            data = yaml.safe_load(f)

        if not data:
            msg = f"Config file is empty: {path}"
            raise ValueError(msg)

        return data

    @staticmethod
    def _read_json(config_path: str | Path) -> dict[str, Any]:
        """Read and parse a JSON config file.

        Args:
            config_path: Path to the JSON file.

        Returns:
            Parsed content as a dict.

        Raises:
            FileNotFoundError: If the file does not exist.
            ValueError: If the file is empty or not valid JSON.

        """
        path = Path(config_path)
        if not path.exists():
            msg = f"Config file not found: {path}"
            raise FileNotFoundError(msg)

        with path.open() as f:
            data = json.load(f)

        if not data:
            msg = f"Config file is empty: {path}"
            raise ValueError(msg)

        return data

    # ------------------------------------------------------------------ #
    # Interface — subclasses define load() with their own signature       #
    # ------------------------------------------------------------------ #
    # SQL:   load(data, passwords: dict[str, str]) -> list[DatabaseConfig]
    # NoSQL: load(data, password: str)             -> NoSQLConnectionEntry
    # Signatures differ too much for a shared abstract contract; the
    # shared value here is the file-reading utilities above.
