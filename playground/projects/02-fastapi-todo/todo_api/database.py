# 这个文件管数据库连接：引擎、表的基类，以及“每个请求拿一次会话”的方法。
# 业务代码不自己 create_engine，避免各处连不同的库、或者忘记关闭会话。
# SQLite 和别的数据库连接参数不一样，这里按地址判断，换数据库时不用改业务函数。
# get_db 用 yield 交给 FastAPI：请求结束时，无论成功失败都会关掉这次会话。
"""SQLAlchemy engine, declarative base, and request session dependency."""

from collections.abc import Generator

from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from todo_api.config import get_settings


# 所有表模型都继承这个基类，SQLAlchemy 才能知道要创建哪些表。
class Base(DeclarativeBase):
    pass


settings = get_settings()
# SQLite 默认禁止连接跨线程用。FastAPI 可能在不同线程处理请求，所以要关掉这道检查。
connect_args = {"check_same_thread": False} if settings.database_url.startswith("sqlite") else {}
engine = create_engine(settings.database_url, connect_args=connect_args)
# expire_on_commit=False：提交后对象上的 id、标题仍能读，不必为了返回响应再查一次。
SessionLocal = sessionmaker(bind=engine, expire_on_commit=False)


# FastAPI 的依赖：进入接口前打开会话，接口返回或抛错后由 with 负责关闭。
# 用 yield 而不是 return，是因为关闭动作必须发生在接口函数执行完之后。
def get_db() -> Generator[Session, None, None]:
    with SessionLocal() as session:
        yield session
