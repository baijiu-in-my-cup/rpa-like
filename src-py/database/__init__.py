from collections.abc import Callable
from contextlib import AbstractContextManager

from sqlalchemy.engine import URL, make_url
from sqlalchemy.orm import Session

from .sqlite_engine import Database

type SessionContext = Callable[[], AbstractContextManager[Session]]


def create_database(database_url: str | URL) -> Database:
    # AI: 当前项目只使用同步 SQLite；拒绝其它驱动，避免异步/同步会话混用
    url = make_url(database_url)
    if url.drivername != "sqlite":
        raise ValueError(f"仅支持 SQLite 数据库，当前为：{url.drivername}")
    return Database(url)
