from abc import ABC, abstractmethod
from typing import Any

from sqlalchemy.engine import Connection, CursorResult, Row


class BaseDAOInterface(ABC):
    """Abstract interface for DAO implementations.

    Note:
        DAOs should be normal instances, not singletons.
        Connection pooling is handled by Engine at driver layer.

    """

    @abstractmethod
    def read(
        self, connection: Connection, query: str, params: list[Any]
    ) -> list[Row]: ...

    @abstractmethod
    def _execute_query(
        self, connection: Connection, query: str, params: list[Any]
    ) -> CursorResult: ...

    @abstractmethod
    def insert_and_retrieve_data(
        self, connection: Connection, query: str, params: list[Any]
    ) -> list[Row]: ...

    @abstractmethod
    def insert(
        self, connection: Connection, query: str, params: list[Any]
    ) -> CursorResult: ...

    @abstractmethod
    def update(
        self, connection: Connection, query: str, params: list[Any]
    ) -> CursorResult: ...

    @abstractmethod
    def delete(
        self, connection: Connection, query: str, params: list[Any]
    ) -> CursorResult: ...
