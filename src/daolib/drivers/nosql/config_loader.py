"""Config loader for NoSQL (MongoDB) database connections.

Supports YAML and JSON config files. Password is always injected at runtime
and never read from the config file.

Expected YAML/JSON structure::

    mongodb:
      host: localhost
      port: 27017
      database: mydb
      username: admin
      min_pool_size: 10
      max_pool_size: 50
      server_selection_timeout_ms: 5000
      use_srv: false
      use_ssl: false

Usage::

    entry = NoSQLConfigLoader.load_from_yaml(
        config_path="config/mongo.yaml",
        password=os.getenv("MONGO_PASS"),
    )
    connector = AppMongoConnector()
    connector._config = entry   # or implement read_and_load_config() using this
"""

import logging
from pathlib import Path
from typing import Any

from daolib.constants import Constants
from daolib.drivers.base_config_loader import AbstractConfigLoader
from daolib.drivers.nosql.config import NoSQLConnectionEntry


logger = logging.getLogger(__name__)

# Top-level key expected in YAML/JSON config files
_MONGODB_KEY = "mongodb"


class NoSQLConfigLoader(AbstractConfigLoader):
    """Load MongoDB connection config from YAML, JSON, or plain dicts.

    All formats funnel into ``load(data, password)`` which is the single
    source of truth for building a ``NoSQLConnectionEntry``.

    Password is always supplied at runtime — never read from the file.
    """

    @staticmethod
    def load_from_yaml(
        config_path: str | Path,
        password: str,
    ) -> NoSQLConnectionEntry:
        """Load MongoDB config from a YAML file.

        Args:
            config_path: Path to the YAML config file.
            password: MongoDB password (injected at runtime, not in file).

        Returns:
            Populated ``NoSQLConnectionEntry``.

        Raises:
            FileNotFoundError: If the file does not exist.
            ValueError: If the file is malformed or missing required keys.

        Example::

            entry = NoSQLConfigLoader.load_from_yaml(
                config_path=Path("config/mongo.yaml"),
                password=os.getenv("MONGO_PASS"),
            )

        """
        data = NoSQLConfigLoader._read_yaml(config_path)
        return NoSQLConfigLoader.load(data, password)

    @staticmethod
    def load_from_json(
        config_path: str | Path,
        password: str,
    ) -> NoSQLConnectionEntry:
        """Load MongoDB config from a JSON file.

        Args:
            config_path: Path to the JSON config file.
            password: MongoDB password (injected at runtime, not in file).

        Returns:
            Populated ``NoSQLConnectionEntry``.

        Raises:
            FileNotFoundError: If the file does not exist.
            ValueError: If the file is malformed or missing required keys.

        Example::

            entry = NoSQLConfigLoader.load_from_json(
                config_path=Path("config/mongo.json"),
                password=os.getenv("MONGO_PASS"),
            )

        """
        data = NoSQLConfigLoader._read_json(config_path)
        return NoSQLConfigLoader.load(data, password)

    @staticmethod
    def load(
        data: dict[str, Any],
        password: str,
    ) -> NoSQLConnectionEntry:
        """Build a ``NoSQLConnectionEntry`` from a raw config dict.

        The dict must contain a top-level ``"mongodb"`` key.
        This is the format-agnostic core used by all other load methods.

        Args:
            data: Parsed config dict (from YAML, JSON, or constructed in code).
            password: MongoDB password.

        Returns:
            Populated ``NoSQLConnectionEntry``.

        Raises:
            ValueError: If the ``mongodb`` block is missing or required
                fields (``host``, ``database``, ``username``) are absent.

        Example::

            entry = NoSQLConfigLoader.load(
                data={"mongodb": {"host": "localhost", "database": "mydb", ...}},
                password="secret",
            )

        """
        if _MONGODB_KEY not in data:
            msg = (
                f"Config is missing top-level '{_MONGODB_KEY}' key. "
                f"Found keys: {list(data.keys())}"
            )
            raise ValueError(msg)

        cfg = data[_MONGODB_KEY]

        # Validate required fields
        _required = (
            Constants.DBConstants.host,
            Constants.DBConstants.database,
            Constants.DBConstants.username,
        )
        missing = [k for k in _required if not cfg.get(k)]
        if missing:
            msg = f"MongoDB config is missing required fields: {missing}"
            raise ValueError(msg)

        if not password:
            logger.warning(
                "MongoDB password is empty. "
                "Pass password=os.getenv('MONGO_PASS') to load()."
            )

        default_port = Constants.DatabaseType.MONGODB.default_port

        return NoSQLConnectionEntry(
            host=cfg[Constants.DBConstants.host],
            port=cfg.get(Constants.DBConstants.port, default_port),
            database=cfg[Constants.DBConstants.database],
            username=cfg[Constants.DBConstants.username],
            password=password,
            min_pool_size=cfg.get(Constants.DBConstants.min_pool_size, 10),
            max_pool_size=cfg.get(Constants.DBConstants.max_pool_size, 50),
            server_selection_timeout_ms=cfg.get(
                Constants.DBConstants.server_selection_timeout_ms, 5000
            ),
            use_srv=cfg.get(Constants.DBConstants.use_srv, False),
            use_ssl=cfg.get(Constants.DBConstants.use_ssl, False),
        )
