"""Unit tests for ConfigLoader (SQL YAML/JSON config loading)."""

import json

import pytest
import yaml

from daolib.drivers.sql.config_loader import ConfigLoader


# ---------------------------------------------------------------------------
# Fixtures / helpers
# ---------------------------------------------------------------------------

_PG_YAML_CONTENT = {
    "databases": {
        "prod-primary": {
            "system": "postgresql",
            "host": "db.prod.com",
            "port": 5432,
            "database": "mydb",
            "username": "app_user",
        }
    }
}

_SQLITE_YAML_CONTENT = {
    "databases": {
        "dev-primary": {
            "system": "sqlite",
            "database": "/tmp/local.db",
            "pool_size": 1,
        }
    }
}

_MULTI_DB_CONTENT = {
    "databases": {
        "prod-primary": {
            "system": "postgresql",
            "host": "primary.db",
            "port": 5432,
            "database": "mydb",
            "username": "user",
        },
        "dev-primary": {
            "system": "mysql",
            "host": "secondary.db",
            "port": 3306,
            "database": "mydb",
            "username": "user",
        },
    }
}


# ---------------------------------------------------------------------------
# load() — dict parsing
# ---------------------------------------------------------------------------


class TestLoad:
    def test_valid_pg_config_returns_one_entry(self):
        configs = ConfigLoader.load(
            _PG_YAML_CONTENT,
            passwords={"prod-primary": "secretpass"},
        )
        assert len(configs) == 1
        assert configs[0].label == "prod-primary"
        assert configs[0].config.system == "postgresql"
        assert configs[0].config.host == "db.prod.com"
        assert configs[0].config.password == "secretpass"

    def test_sqlite_no_password_required(self):
        configs = ConfigLoader.load(_SQLITE_YAML_CONTENT, passwords={})
        assert len(configs) == 1
        assert configs[0].config.system == "sqlite"
        assert configs[0].config.password == ""
        assert configs[0].config.username == ""

    def test_missing_password_for_non_sqlite_skips_entry(self):
        configs = ConfigLoader.load(_PG_YAML_CONTENT, passwords={})
        # Entry skipped because no password provided
        assert configs == []

    def test_multiple_dbs_one_missing_password_partial_result(self):
        configs = ConfigLoader.load(
            _MULTI_DB_CONTENT,
            passwords={"prod-primary": "pass1"},  # dev-primary missing
        )
        assert len(configs) == 1
        assert configs[0].label == "prod-primary"

    def test_empty_databases_block_returns_empty_list(self):
        configs = ConfigLoader.load({"databases": {}}, passwords={})
        assert configs == []

    def test_critical_flag_set_by_default(self):
        configs = ConfigLoader.load(
            _PG_YAML_CONTENT,
            passwords={"prod-primary": "pass"},
        )
        assert configs[0].critical is True


# ---------------------------------------------------------------------------
# load_from_yaml()
# ---------------------------------------------------------------------------


class TestLoadFromYaml:
    def test_valid_yaml_file(self, tmp_path):
        config_file = tmp_path / "db.yaml"
        config_file.write_text(yaml.dump(_PG_YAML_CONTENT))

        configs = ConfigLoader.load_from_yaml(
            config_path=config_file,
            passwords={"prod-primary": "yamlpass"},
        )
        assert len(configs) == 1
        assert configs[0].config.password == "yamlpass"

    def test_file_not_found_raises(self, tmp_path):
        with pytest.raises(FileNotFoundError):
            ConfigLoader.load_from_yaml(
                config_path=tmp_path / "nonexistent.yaml",
                passwords={},
            )

    def test_empty_yaml_file_raises(self, tmp_path):
        config_file = tmp_path / "empty.yaml"
        config_file.write_text("")

        with pytest.raises(ValueError, match="empty"):
            ConfigLoader.load_from_yaml(config_path=config_file, passwords={})

    def test_path_object_accepted(self, tmp_path):
        from pathlib import Path

        config_file = Path(tmp_path) / "db.yaml"
        config_file.write_text(yaml.dump(_PG_YAML_CONTENT))

        configs = ConfigLoader.load_from_yaml(
            config_path=config_file, passwords={"prod-primary": "p"}
        )
        assert len(configs) == 1


# ---------------------------------------------------------------------------
# load_from_json()
# ---------------------------------------------------------------------------


class TestLoadFromJson:
    def test_valid_json_file(self, tmp_path):
        config_file = tmp_path / "db.json"
        config_file.write_text(json.dumps(_PG_YAML_CONTENT))

        configs = ConfigLoader.load_from_json(
            config_path=config_file,
            passwords={"prod-primary": "jsonpass"},
        )
        assert len(configs) == 1
        assert configs[0].config.password == "jsonpass"

    def test_file_not_found_raises(self, tmp_path):
        with pytest.raises(FileNotFoundError):
            ConfigLoader.load_from_json(
                config_path=tmp_path / "nonexistent.json",
                passwords={},
            )

    def test_sqlite_from_json(self, tmp_path):
        config_file = tmp_path / "sqlite.json"
        config_file.write_text(json.dumps(_SQLITE_YAML_CONTENT))

        configs = ConfigLoader.load_from_json(config_path=config_file, passwords={})
        assert len(configs) == 1
        assert configs[0].config.system == "sqlite"
