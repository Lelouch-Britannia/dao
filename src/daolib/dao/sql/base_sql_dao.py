from typing import Any

from pandas import DataFrame, read_sql
from sqlalchemy import text
from sqlalchemy.engine import Connection, CursorResult, Row
from sqlalchemy.exc import (
    DataError,
    IntegrityError,
    OperationalError,
    ProgrammingError,
    SQLAlchemyError,
)

from daolib.constants import DaoErrorCode
from daolib.drivers.sql.connection_factory import ConnectionFactory
from daolib.drivers.sql.dao_interface import BaseDAOInterface
from daolib.exceptions import SqlDaoException


class BaseHelperSqlDao(BaseDAOInterface):
    """Base DAO for raw SQL execution using SQLAlchemy connections.

    Provides query execution helpers with automatic exception mapping.
    Use with @InjectConnection decorator for connection management.

    Usage:
        factory = ConnectionFactory()
        dao = UserDao(factory, default_label="prod-primary")

        @InjectConnection(is_write=True)
        def create_user(self, connection, username):
            return self.insert(connection, "INSERT INTO users...", [username])
    """

    def __init__(self, factory: ConnectionFactory, default_label: str | None = None):
        """Initialize DAO with connection factory.

        Args:
            factory: ConnectionFactory instance for database access
            default_label: Default database label for @InjectConnection decorator.
                          If None, db_label must be specified in decorator.
        """
        self.factory = factory
        self.default_label = default_label

    def _execute_query(
        self, connection: Connection, query: str, params: list[Any]
    ) -> CursorResult:
        """Execute DML statement (INSERT, UPDATE, DELETE) using SQLAlchemy connection.

        Args:
            connection: SQLAlchemy connection (injected by decorator)
            query: SQL query with ? placeholders
            params: List of parameter values

        Returns:
            CursorResult with rowcount and other metadata

        Note:
            Transaction management handled by @InjectConnection decorator.
            Query logging handled by SQLQueryLogger at driver layer.
        """
        try:
            # Convert ? placeholders to :param format for text()
            query_dict, params_dict = self._convert_params_to_dict(query, params)
            result = connection.execute(text(query_dict), params_dict)
            return result
        except IntegrityError as e:
            raise SqlDaoException(
                DaoErrorCode.INTEGRITY_ERROR, f"Integrity constraint violation: {e}"
            ) from e
        except OperationalError as e:
            raise SqlDaoException(
                DaoErrorCode.OPERATIONAL_ERROR, f"Database operational error: {e}"
            ) from e
        except DataError as e:
            raise SqlDaoException(
                DaoErrorCode.DATA_ERROR, f"Invalid data type or value: {e}"
            ) from e
        except ProgrammingError as e:
            raise SqlDaoException(
                DaoErrorCode.PROGRAMMING_ERROR, f"SQL syntax or schema error: {e}"
            ) from e
        except SQLAlchemyError as e:
            raise SqlDaoException(
                DaoErrorCode.SQLALCHEMY_ERROR, f"SQLAlchemy error: {e}"
            ) from e
        except Exception as e:
            raise SqlDaoException(
                DaoErrorCode.UNKNOWN_ERROR, f"Unexpected error: {e}"
            ) from e

    def _execute_and_retrieve(
        self, connection: Connection, query: str, params: list[Any]
    ) -> list[Row]:
        """Execute SELECT query and return all rows.

        Args:
            connection: SQLAlchemy connection (injected by decorator)
            query: SQL SELECT query with ? placeholders
            params: List of parameter values

        Returns:
            List of Row objects (tuple-like, can access by index or column name)

        Note:
            Query logging handled by SQLQueryLogger at driver layer.
        """
        try:
            # Convert ? placeholders to :param format for text()
            query_dict, params_dict = self._convert_params_to_dict(query, params)
            result = connection.execute(text(query_dict), params_dict)
            return result.fetchall()
        except IntegrityError as e:
            raise SqlDaoException(
                DaoErrorCode.INTEGRITY_SELECT, f"Integrity error during SELECT: {e}"
            ) from e
        except OperationalError as e:
            raise SqlDaoException(
                DaoErrorCode.OPERATIONAL_SELECT, f"Operational error during SELECT: {e}"
            ) from e
        except DataError as e:
            raise SqlDaoException(
                DaoErrorCode.DATA_SELECT, f"Data error during SELECT: {e}"
            ) from e
        except ProgrammingError as e:
            raise SqlDaoException(
                DaoErrorCode.PROGRAMMING_SELECT, f"Programming error during SELECT: {e}"
            ) from e
        except SQLAlchemyError as e:
            raise SqlDaoException(
                DaoErrorCode.SQLALCHEMY_ERROR, f"SQLAlchemy error: {e}"
            ) from e
        except Exception as e:
            raise SqlDaoException(
                DaoErrorCode.UNKNOWN_ERROR, f"Unexpected error: {e}"
            ) from e

    def read(self, connection: Connection, query: str, params: list[Any]) -> list[Row]:
        """Execute SELECT query and return all rows."""
        return self._execute_and_retrieve(connection, query, params)

    def insert(
        self, connection: Connection, query: str, params: list[Any]
    ) -> CursorResult:
        """Execute INSERT query and return result with rowcount/lastrowid."""
        return self._execute_query(connection, query, params)

    def insert_and_retrieve_data(
        self, connection: Connection, query: str, params: list[Any]
    ) -> list[Row]:
        """Execute INSERT with RETURNING clause and fetch rows."""
        return self._execute_and_retrieve(connection, query, params)

    def update(
        self, connection: Connection, query: str, params: list[Any]
    ) -> CursorResult:
        """Execute UPDATE query and return result with rowcount."""
        return self._execute_query(connection, query, params)

    def delete(
        self, connection: Connection, query: str, params: list[Any]
    ) -> CursorResult:
        """Execute DELETE query and return result with rowcount."""
        return self._execute_query(connection, query, params)

    @staticmethod
    def _convert_params_to_dict(query: str, params: list[Any]) -> tuple[str, dict]:
        """Convert ? placeholders to :param0, :param1 format for SQLAlchemy text().

        Args:
            query: SQL query with ? placeholders
            params: List of parameter values

        Returns:
            Tuple of (converted_query, param_dict)
        """
        param_dict = {f"param{i}": val for i, val in enumerate(params)}
        converted_query = query
        for i in range(len(params)):
            # Replace first occurrence of ? with :paramN
            converted_query = converted_query.replace("?", f":param{i}", 1)
        return converted_query, param_dict

    @staticmethod
    def _read_from_pandas(
        connection: Connection, query: str, params: list[Any] | None = None
    ) -> DataFrame:
        """Execute query and return results as pandas DataFrame.

        Args:
            connection: SQLAlchemy connection object.
            query: SQL SELECT query string.
            params: Optional list of parameter values.

        Returns:
            DataFrame containing query results.
        """
        params = params or []
        try:
            # SQLAlchemy 2.0: pass connection directly (no .connection accessor)
            return read_sql(sql=query, con=connection, params=params)
        except Exception as e:
            raise SqlDaoException(
                err_code=DaoErrorCode.UNKNOWN_ERROR, msg=f"Pandas read error: {e}"
            )

    @staticmethod
    def _placeholder_replacement(num: int) -> str:
        return f"({', '.join(['?' for _ in range(num)])})"

    @staticmethod
    def map_insert_values_from_df(df: DataFrame) -> str:
        return str(
            [tuple([df.loc[i, col] for col in df.columns]) for i in range(len(df))]
        )[1:-1]

    @staticmethod
    def df_placeholders_mapping(df: DataFrame) -> tuple[str, list[Any]]:
        placeholders = ", ".join(["?" for _ in range(len(df.columns))])
        values_placeholders = ", ".join([f"({placeholders})" for _ in range(len(df))])
        params: list[Any] = [
            item for sublist in df.to_dict("records") for item in sublist.values()
        ]
        return values_placeholders, params
