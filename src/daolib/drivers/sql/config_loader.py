import logging
from pathlib import Path
from typing import Any

from daolib.constants import Constants
from daolib.drivers.base_config_loader import AbstractConfigLoader
from daolib.drivers.sql.config import DbConnectionEntry
from daolib.drivers.sql.database_config import DatabaseConfig


logging = logging.getLogger(__name__)


class ConfigLoader(AbstractConfigLoader):
    """Load database configurations from YAML or JSON files.

    Usage:
        loader = ConfigLoader()
        configs = loader.load_from_yaml(
            config_path=Path("config/production.yaml"),
            passwords={
                "prod-primary": "DB_PASSWORD_PROD_WRITE",
                "prod-secondary": "DB_PASSWORD_PROD_READ"
            }
        )

        factory = ConnectionFactory()
        for config in configs:
            factory.register_database(config)
    """

    @staticmethod
    def load_from_yaml(
        config_path: str | Path,
        passwords: dict[str, str],
    ) -> list[DatabaseConfig]:
        """Load database configurations from YAML file.

        Args:
            config_path: Path to YAML configuration file (string or Path object)
            passwords: Database passwords mapping with database labels

        Returns:
            List of DatabaseConfig objects

        """
        data = ConfigLoader._read_yaml(config_path)
        return ConfigLoader.load(data, passwords)

    @staticmethod
    def load_from_json(
        config_path: str | Path,
        passwords: dict[str, str],
    ) -> list[DatabaseConfig]:
        """Load database configurations from JSON file.

        Args:
            config_path: Path to JSON configuration file (string or Path object)
            passwords: Database passwords mapping with database labels

        Returns:
            List of DatabaseConfig objects

        """
        data = ConfigLoader._read_json(config_path)
        return ConfigLoader.load(data, passwords)

    @staticmethod
    def load(
        data: dict[str, Any],
        passwords: dict[str, str],
    ) -> list[DatabaseConfig]:
        """Load database configurations from list of dictionaries.

        Args:
            data: Database configuration dictionary with a top-level ``databases`` key
            passwords: Database passwords mapping with database labels

        """
        databases = data.get("databases", {})

        db_configs = []

        for label, config in databases.items():
            # Get database system type first to check if it's SQLite
            system = config.get(Constants.DBConstants.system, "MSSQL")

            # SQLite-specific handling: no password required, use 'database' field as file path
            if system.lower() == "sqlite":
                password = ""
                username = ""
                path = config.get(
                    Constants.DBConstants.database,
                    "",
                )  # Use database field as path
                logging.info("SQLite database '%s' detected - path: %s", label, path)
                # SQLite uses SingletonThreadPool which only supports pool_size=1
            else:
                # Non-SQLite databases require password from mapping
                password = passwords.get(label, "")
                username = config.get(Constants.DBConstants.username, "root")
                path = ""

                if not password:
                    logging.error(
                        "Password for database '%s' not found in provided mapping",
                        label,
                    )
                    continue  # Skip this database if password is missing

            # Determine default port
            default_port = Constants.DatabaseType.from_string(system).default_port

            # SSL configuration logic - convert None to False for Pydantic validation
            use_ssl = config.get(Constants.DBConstants.use_ssl, False)
            ssl_verify = config.get(Constants.DBConstants.ssl_verify, False)
            trust_cert = config.get(Constants.DBConstants.trust_cert, False)

            # Business rule: trust_cert=True implies use_ssl=True and ssl_verify=False
            if trust_cert is True:
                use_ssl = True
                ssl_verify = False

            # Build entry - provide same defaults as Pydantic Field definitions
            entry = DbConnectionEntry(
                system=system,
                username=username,
                password=password,
                database=config.get(Constants.DBConstants.database, "development"),
                host=config.get(Constants.DBConstants.host, "localhost"),
                port=config.get(Constants.DBConstants.port, default_port),
                path=path,  # SQLite file path
                # SQLite only supports pool_size=1 (SingletonThreadPool); default 10 for others
                pool_size=config.get(
                    Constants.DBConstants.pool_size,
                    1 if system.lower() == Constants.DatabaseType.SQLITE.value else 10,
                ),
                max_overflow=config.get(Constants.DBConstants.max_overflow, 5),
                pool_recycle=config.get(Constants.DBConstants.pool_recycle, 3600),
                pool_timeout=config.get(Constants.DBConstants.pool_timeout, 30),
                query_timeout=config.get(
                    Constants.DBConstants.query_timeout,
                    180,
                ),  # 3 minutes default
                # SSL parameters
                use_ssl=use_ssl,
                ssl_verify=ssl_verify,
                ssl_ca_path=config.get(Constants.DBConstants.ssl_ca_path, ""),
                trust_cert=trust_cert,
            )

            db_config = DatabaseConfig(label=label, config=entry, critical=True)
            db_configs.append(db_config)

        return db_configs
