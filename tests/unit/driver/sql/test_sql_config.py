"""Unit tests for DbConnectionEntry (SQL config model).

Covers Pydantic validators, connection string generation,
SSL params, safe_host_label, and __repr__ password redaction.
"""

from unittest.mock import patch

import pytest
from pydantic import ValidationError

from daolib.drivers.sql.config import DbConnectionEntry


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _pg(**kw) -> DbConnectionEntry:
    defaults = {
        "system": "postgresql",
        "username": "user",
        "password": "pass",
        "host": "localhost",
        "database": "mydb",
        "port": 5432,
    }
    defaults.update(kw)
    return DbConnectionEntry(**defaults)


def _sqlite(path: str = "/tmp/test.db") -> DbConnectionEntry:
    return DbConnectionEntry(
        system="sqlite",
        username="",
        password="",
        host="",
        database="",
        port=0,
        pool_size=1,
        path=path,
    )


# ---------------------------------------------------------------------------
# Valid construction
# ---------------------------------------------------------------------------


class TestValidConstruction:
    def test_postgresql(self, pg_entry):
        assert pg_entry.system == "postgresql"

    def test_mysql(self, mysql_entry):
        assert mysql_entry.system == "mysql"

    def test_sqlite(self, sqlite_entry):
        assert sqlite_entry.system == "sqlite"

    def test_mssql(self, mssql_entry):
        assert mssql_entry.system == "mssql"
        # Default ODBC driver injected automatically
        assert mssql_entry.odbc_driver == {"driver": "ODBC Driver 18 for SQL Server"}


# ---------------------------------------------------------------------------
# Port validator
# ---------------------------------------------------------------------------


class TestPortValidator:
    def test_negative_port_raises(self):
        # Pydantic's ge=0 field constraint fires before the custom validator
        with pytest.raises(ValidationError, match="greater than or equal to 0"):
            _pg(port=-1)

    def test_port_above_max_raises(self):
        with pytest.raises(ValidationError, match="Port number must be between"):
            _pg(port=65536)

    def test_port_zero_valid_for_sqlite(self, sqlite_entry):
        assert sqlite_entry.port == 0

    def test_port_at_max_boundary(self):
        entry = _pg(port=65535)
        assert entry.port == 65535


# ---------------------------------------------------------------------------
# Pool coherence validator
# ---------------------------------------------------------------------------


class TestPoolCoherence:
    def test_sqlite_pool_size_above_one_raises(self):
        with pytest.raises(ValidationError, match="SQLite pool_size must be 1"):
            _sqlite().__class__(
                system="sqlite",
                username="",
                password="",
                host="",
                database="",
                port=0,
                pool_size=2,
                path="/tmp/test.db",
            )

    def test_total_pool_exceeds_max_raises(self):
        with pytest.raises(ValidationError, match="Total pool capacity"):
            _pg(pool_size=90, max_overflow=20)

    def test_pool_timeout_exceeds_recycle_raises(self):
        with pytest.raises(
            ValidationError, match=r"pool_timeout.*should be less than pool_recycle"
        ):
            _pg(pool_timeout=4000, pool_recycle=300)

    def test_valid_pool_boundaries(self):
        # pool_size + max_overflow = 100 (exact max, allowed)
        entry = _pg(pool_size=90, max_overflow=10)
        assert entry.pool_size == 90


# ---------------------------------------------------------------------------
# System-specific validator
# ---------------------------------------------------------------------------


class TestSystemSpecificValidator:
    def test_unsupported_system_raises(self):
        with pytest.raises(ValidationError, match="Unsupported database type"):
            _pg(system="oracle")

    def test_trust_cert_and_ssl_verify_conflict_raises(self):
        with pytest.raises(ValidationError, match="Conflicting options"):
            _pg(trust_cert=True, ssl_verify=True, use_ssl=True)

    def test_sqlite_with_port_raises(self):
        with pytest.raises(ValidationError, match="SQLite does not use port numbers"):
            DbConnectionEntry(
                system="sqlite",
                username="",
                password="",
                host="",
                database="",
                port=5432,
                pool_size=1,
                path="/tmp/test.db",
            )

    def test_sqlite_with_credentials_raises(self):
        with pytest.raises(
            ValidationError, match="SQLite does not support authentication"
        ):
            DbConnectionEntry(
                system="sqlite",
                username="user",
                password="pass",
                host="",
                database="",
                port=0,
                pool_size=1,
                path="/tmp/test.db",
            )

    def test_sqlite_without_path_raises(self):
        with pytest.raises(ValidationError, match="SQLite requires a 'path' parameter"):
            DbConnectionEntry(
                system="sqlite",
                username="",
                password="",
                host="",
                database="",
                port=0,
                pool_size=1,
                path="",
            )

    def test_postgresql_without_username_raises(self):
        with pytest.raises(ValidationError, match="requires username and password"):
            _pg(username="")

    def test_postgresql_with_port_zero_raises(self):
        with pytest.raises(ValidationError, match="requires a valid port number"):
            _pg(port=0)

    def test_mssql_default_odbc_driver_injected(self, mssql_entry):
        assert "driver" in mssql_entry.odbc_driver


# ---------------------------------------------------------------------------
# connection_string property
# ---------------------------------------------------------------------------


class TestConnectionString:
    def test_postgresql_uri_format(self):
        entry = _pg(
            username="user",
            password="pass",
            host="db.local",
            port=5432,
            database="prod",
        )
        uri = entry.connection_string
        assert uri.startswith("postgresql+psycopg2://")
        assert "user:pass@db.local:5432/prod" in uri

    def test_mysql_uri_format(self):
        entry = DbConnectionEntry(
            system="mysql",
            username="admin",
            password="secret",
            host="mysql.local",
            database="shop",
            port=3306,
        )
        uri = entry.connection_string
        assert uri.startswith("mysql+pymysql://")
        assert "admin:secret@mysql.local:3306/shop" in uri

    def test_sqlite_uri_format(self, sqlite_entry):
        assert sqlite_entry.connection_string == "sqlite:////tmp/test.db"

    def test_mssql_uri_format(self, mssql_entry):
        uri = mssql_entry.connection_string
        assert uri.startswith("mssql+pyodbc://?odbc_connect=")
        assert "odbc_connect=" in uri

    def test_special_chars_in_password_are_url_encoded(self):
        entry = _pg(username="user@domain", password="p@ss:word/123")
        uri = entry.connection_string
        # Raw special chars must not appear in the auth section
        assert "p@ss:word/123" not in uri
        assert "user@domain" not in uri.split("@")[-1]  # not in host part


# ---------------------------------------------------------------------------
# build_ssl_query_params
# ---------------------------------------------------------------------------


class TestBuildSslQueryParams:
    def test_no_ssl_returns_empty(self, pg_entry):
        assert pg_entry.build_ssl_query_params() == ""

    def test_mssql_always_returns_empty(self, mssql_entry):
        # MSSQL SSL is embedded in connection_string, not query params
        entry = DbConnectionEntry(
            system="mssql",
            username="u",
            password="p",
            host="h",
            database="db",
            port=1433,
            use_ssl=True,
        )
        assert entry.build_ssl_query_params() == ""

    def test_postgresql_ssl_basic(self):
        entry = _pg(use_ssl=True)
        params = entry.build_ssl_query_params()
        assert "sslmode=require" in params

    def test_postgresql_ssl_with_ca(self):
        with patch("pathlib.Path.exists", return_value=True):
            entry = _pg(use_ssl=True, ssl_verify=True, ssl_ca_path="/certs/ca.pem")
        params = entry.build_ssl_query_params()
        assert "sslrootcert=/certs/ca.pem" in params
        assert "sslcertmode=verify-full" in params

    def test_mysql_ssl_with_ca(self):
        with patch("pathlib.Path.exists", return_value=True):
            entry = DbConnectionEntry(
                system="mysql",
                username="u",
                password="p",
                host="h",
                database="db",
                port=3306,
                use_ssl=True,
                ssl_verify=True,
                ssl_ca_path="/certs/ca.pem",
            )
        params = entry.build_ssl_query_params()
        assert "ssl_ca=/certs/ca.pem" in params
        assert "ssl_verify_cert=True" in params


# ---------------------------------------------------------------------------
# safe_host_label
# ---------------------------------------------------------------------------


class TestSafeHostLabel:
    def test_sqlite_returns_path(self, sqlite_entry):
        assert sqlite_entry.safe_host_label() == "/tmp/test.db"

    def test_network_db_returns_host_port(self, pg_entry):
        assert pg_entry.safe_host_label() == "localhost:5432"


# ---------------------------------------------------------------------------
# __repr__ password redaction
# ---------------------------------------------------------------------------


class TestRepr:
    def test_password_not_in_repr(self, pg_entry):
        r = repr(pg_entry)
        assert "secret" not in r
        assert pg_entry.password not in r

    def test_host_in_repr(self, pg_entry):
        assert "localhost" in repr(pg_entry)

    def test_database_in_repr(self, pg_entry):
        assert "mydb" in repr(pg_entry)

    def test_ssl_disabled_shown(self, pg_entry):
        assert "ssl=disabled" in repr(pg_entry)

    def test_ssl_enabled_shown(self):
        entry = _pg(use_ssl=True)
        assert "ssl=enabled" in repr(entry)
