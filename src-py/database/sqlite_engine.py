import json
import pathlib
from collections.abc import Generator
from contextlib import contextmanager
from types import TracebackType
from typing import Protocol, Self

from sqlalchemy import URL, create_engine, event
from sqlalchemy.engine import Engine, make_url
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker


class MappedBase(DeclarativeBase):
    __abstract__: bool = True


class _DbapiCursor(Protocol):
    def execute(self, statement: str) -> object: ...

    def close(self) -> None: ...


class _DbapiConnection(Protocol):
    # AI: connect 事件拿到驱动级连接，SQLAlchemy 没有统一类型；
    # 用最小协议替代 object 加 type: ignore，漏掉属性时静态检查会直接报错
    def cursor(self) -> _DbapiCursor: ...


class Database:
    database_url: URL
    engine: Engine
    session_factory: sessionmaker[Session]
    _connected: bool

    def __init__(self, database_url: str | URL) -> None:
        url = make_url(database_url)
        if url.drivername != "sqlite":
            raise ValueError(
                f"数据库 URL 必须使用 sqlite 驱动，当前为：{url.drivername}"
            )
        if not url.database:
            raise ValueError("数据库 URL 缺少数据库路径")

        # AI: SQLite 不会自动创建父目录；统一在此创建，避免每个调用方重复处理路径
        pathlib.Path(url.database).parent.mkdir(parents=True, exist_ok=True)
        self.database_url = url
        self.engine = create_engine(
            url,
            json_serializer=lambda value: json.dumps(value, ensure_ascii=False),
            pool_pre_ping=True,
        )
        event.listen(self.engine, "connect", self._enable_sqlite_pragmas)
        self.session_factory = sessionmaker(
            bind=self.engine,
            class_=Session,
            expire_on_commit=False,
        )
        self._connected = False

    @staticmethod
    def _enable_sqlite_pragmas(
        dbapi_connection: _DbapiConnection,
        _connection_record: object,
    ) -> None:
        # AI: 外键级联与 busy_timeout 是 SQLite 连接级设置，必须在每条新连接上重放
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.execute("PRAGMA busy_timeout=3000")
        cursor.close()

    def connect(self) -> Self:
        if self._connected:
            raise RuntimeError("数据库已连接，请勿重复调用 connect()")
        MappedBase.metadata.create_all(self.engine)
        self._connected = True
        return self

    def disconnect(self) -> None:
        if not self._connected:
            raise RuntimeError("数据库尚未连接，请先调用 connect()")
        self.engine.dispose()
        self._connected = False

    def __enter__(self) -> Self:
        return self.connect()

    def __exit__(
        self,
        exc_type: type[BaseException] | None = None,
        exc_val: BaseException | None = None,
        traceback: TracebackType | None = None,
    ) -> None:
        self.disconnect()

    @contextmanager
    def session(self) -> Generator[Session]:
        if not self._connected:
            raise RuntimeError("数据库尚未连接，请先调用 connect()")
        with self.session_factory() as session:
            try:
                yield session
                session.commit()
            except BaseException:
                session.rollback()
                raise
