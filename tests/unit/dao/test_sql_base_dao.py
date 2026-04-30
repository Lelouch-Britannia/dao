"""Unit tests for BaseHelperSqlDao.

All tests use a mock Connection — no real DB or engine needed.
"""

from unittest.mock import MagicMock, patch

import pandas as pd
import pytest
from sqlalchemy.exc import (
    DataError,
    IntegrityError,
    OperationalError,
    ProgrammingError,
    SQLAlchemyError,
)

from daolib.constants import DaoErrorCode
from daolib.dao.sql.base_sql_dao import BaseHelperSqlDao
from daolib.exceptions import SqlDaoException


# ---------------------------------------------------------------------------
# Concrete subclass for testing (BaseHelperSqlDao is abstract via interface)
# ---------------------------------------------------------------------------


class _ConcreteDao(BaseHelperSqlDao):
    """Minimal concrete DAO for testing base class behaviour."""


def _dao(label="prod-primary") -> _ConcreteDao:
    return _ConcreteDao(factory=MagicMock(), default_label=label)


def _mock_conn(return_rows=None, side_effect=None):
    """Build a mock Connection whose execute() behaves as specified."""
    conn = MagicMock()
    result = MagicMock()
    result.fetchall.return_value = return_rows or []
    if side_effect:
        conn.execute.side_effect = side_effect
    else:
        conn.execute.return_value = result
    return conn, result


# ---------------------------------------------------------------------------
# _convert_params_to_dict
# ---------------------------------------------------------------------------


class TestConvertParamsToDict:
    def test_no_params_query_unchanged(self):
        q, d = BaseHelperSqlDao._convert_params_to_dict("SELECT 1", [])
        assert q == "SELECT 1"
        assert d == {}

    def test_single_param_replaced(self):
        q, d = BaseHelperSqlDao._convert_params_to_dict(
            "SELECT * FROM t WHERE id = ?", [42]
        )
        assert q == "SELECT * FROM t WHERE id = :param0"
        assert d == {"param0": 42}

    def test_multiple_params_replaced_in_order(self):
        q, d = BaseHelperSqlDao._convert_params_to_dict(
            "INSERT INTO t (a, b, c) VALUES (?, ?, ?)", ["x", 2, None]
        )
        assert q == "INSERT INTO t (a, b, c) VALUES (:param0, :param1, :param2)"
        assert d == {"param0": "x", "param1": 2, "param2": None}

    def test_question_marks_replaced_sequentially(self):
        q, _d = BaseHelperSqlDao._convert_params_to_dict("? AND ?", [1, 2])
        assert ":param0" in q
        assert ":param1" in q
        assert "?" not in q


# ---------------------------------------------------------------------------
# _execute_query — happy path
# ---------------------------------------------------------------------------


class TestExecuteQueryHappyPath:
    def test_returns_cursor_result(self):
        dao = _dao()
        conn, result = _mock_conn()
        ret = dao._execute_query(conn, "INSERT INTO t VALUES (?)", [1])
        assert ret is result

    def test_connection_execute_called_with_text(self):
        dao = _dao()
        conn, _ = _mock_conn()
        dao._execute_query(conn, "UPDATE t SET a = ? WHERE id = ?", ["v", 10])
        conn.execute.assert_called_once()


# ---------------------------------------------------------------------------
# _execute_query — exception mapping
# ---------------------------------------------------------------------------


class TestExecuteQueryExceptionMapping:
    @pytest.mark.parametrize(
        ("exc_cls", "expected_code"),
        [
            (IntegrityError, DaoErrorCode.INTEGRITY_ERROR),
            (OperationalError, DaoErrorCode.OPERATIONAL_ERROR),
            (DataError, DaoErrorCode.DATA_ERROR),
            (ProgrammingError, DaoErrorCode.PROGRAMMING_ERROR),
        ],
    )
    def test_sqlalchemy_exceptions_mapped(self, exc_cls, expected_code):
        dao = _dao()
        conn, _ = _mock_conn(side_effect=exc_cls("err", None, None))
        with pytest.raises(SqlDaoException) as exc_info:
            dao._execute_query(conn, "INSERT INTO t VALUES (?)", [1])
        assert exc_info.value.err_code == expected_code

    def test_sqlalchemy_error_base_mapped(self):
        dao = _dao()
        conn, _ = _mock_conn(side_effect=SQLAlchemyError("generic"))
        with pytest.raises(SqlDaoException) as exc_info:
            dao._execute_query(conn, "DELETE FROM t", [])
        assert exc_info.value.err_code == DaoErrorCode.SQLALCHEMY_ERROR

    def test_generic_exception_mapped_to_unknown(self):
        dao = _dao()
        conn, _ = _mock_conn(side_effect=RuntimeError("boom"))
        with pytest.raises(SqlDaoException) as exc_info:
            dao._execute_query(conn, "DELETE FROM t", [])
        assert exc_info.value.err_code == DaoErrorCode.UNKNOWN_ERROR


# ---------------------------------------------------------------------------
# _execute_and_retrieve — happy path
# ---------------------------------------------------------------------------


class TestExecuteAndRetrieveHappyPath:
    def test_returns_list_of_rows(self):
        dao = _dao()
        rows = [MagicMock(), MagicMock()]
        conn, _ = _mock_conn(return_rows=rows)
        result = dao._execute_and_retrieve(conn, "SELECT * FROM t WHERE id = ?", [1])
        assert result == rows

    def test_empty_result_returns_empty_list(self):
        dao = _dao()
        conn, _ = _mock_conn(return_rows=[])
        result = dao._execute_and_retrieve(conn, "SELECT * FROM t", [])
        assert result == []


# ---------------------------------------------------------------------------
# _execute_and_retrieve — SELECT-specific exception codes
# ---------------------------------------------------------------------------


class TestExecuteAndRetrieveExceptionMapping:
    @pytest.mark.parametrize(
        ("exc_cls", "expected_code"),
        [
            (IntegrityError, DaoErrorCode.INTEGRITY_SELECT),
            (OperationalError, DaoErrorCode.OPERATIONAL_SELECT),
            (DataError, DaoErrorCode.DATA_SELECT),
            (ProgrammingError, DaoErrorCode.PROGRAMMING_SELECT),
            (SQLAlchemyError, DaoErrorCode.SQLALCHEMY_ERROR),
        ],
    )
    def test_select_exceptions_mapped(self, exc_cls, expected_code):
        dao = _dao()
        conn, _ = _mock_conn(side_effect=exc_cls("err", None, None))
        with pytest.raises(SqlDaoException) as exc_info:
            dao._execute_and_retrieve(conn, "SELECT * FROM t WHERE id = ?", [1])
        assert exc_info.value.err_code == expected_code

    def test_generic_exception_mapped_to_unknown(self):
        dao = _dao()
        conn, _ = _mock_conn(side_effect=ValueError("bad value"))
        with pytest.raises(SqlDaoException) as exc_info:
            dao._execute_and_retrieve(conn, "SELECT 1", [])
        assert exc_info.value.err_code == DaoErrorCode.UNKNOWN_ERROR


# ---------------------------------------------------------------------------
# CRUD delegates
# ---------------------------------------------------------------------------


class TestCrudDelegates:
    def test_read_delegates_to_execute_and_retrieve(self):
        dao = _dao()
        rows = [MagicMock()]
        conn, _ = _mock_conn(return_rows=rows)
        result = dao.read(conn, "SELECT * FROM t WHERE id = ?", [1])
        assert result == rows

    def test_insert_delegates_to_execute_query(self):
        dao = _dao()
        conn, cursor = _mock_conn()
        result = dao.insert(conn, "INSERT INTO t (a) VALUES (?)", ["v"])
        assert result is cursor

    def test_update_delegates_to_execute_query(self):
        dao = _dao()
        conn, cursor = _mock_conn()
        result = dao.update(conn, "UPDATE t SET a = ? WHERE id = ?", ["v", 1])
        assert result is cursor

    def test_delete_delegates_to_execute_query(self):
        dao = _dao()
        conn, cursor = _mock_conn()
        result = dao.delete(conn, "DELETE FROM t WHERE id = ?", [1])
        assert result is cursor

    def test_insert_and_retrieve_data_delegates_to_execute_and_retrieve(self):
        dao = _dao()
        rows = [MagicMock()]
        conn, _ = _mock_conn(return_rows=rows)
        result = dao.insert_and_retrieve_data(
            conn, "INSERT INTO t VALUES (?) RETURNING id", [1]
        )
        assert result == rows


# ---------------------------------------------------------------------------
# _placeholder_replacement
# ---------------------------------------------------------------------------


class TestPlaceholderReplacement:
    def test_single_placeholder(self):
        assert BaseHelperSqlDao._placeholder_replacement(1) == "(?)"

    def test_three_placeholders(self):
        assert BaseHelperSqlDao._placeholder_replacement(3) == "(?, ?, ?)"

    def test_zero_placeholders(self):
        assert BaseHelperSqlDao._placeholder_replacement(0) == "()"


# ---------------------------------------------------------------------------
# df_placeholders_mapping
# ---------------------------------------------------------------------------


class TestDfPlaceholdersMapping:
    def test_two_columns_two_rows(self):
        df = pd.DataFrame({"name": ["Alice", "Bob"], "age": [30, 25]})
        placeholders, params = BaseHelperSqlDao.df_placeholders_mapping(df)
        assert placeholders == "(?, ?), (?, ?)"
        assert params == ["Alice", 30, "Bob", 25]

    def test_single_row_single_column(self):
        df = pd.DataFrame({"id": [1]})
        placeholders, params = BaseHelperSqlDao.df_placeholders_mapping(df)
        assert placeholders == "(?)"
        assert params == [1]
