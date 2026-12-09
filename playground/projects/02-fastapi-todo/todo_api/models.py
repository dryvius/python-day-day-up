# 待办表在数据库里长什么样：有哪些列、什么类型、哪些不能为空。
# 它只描述存储结构，不处理 HTTP，也不决定“没找到时返回 404”。
# 和 schemas.py 分开，是因为数据库一行和接口里进出的 JSON 以后可能不一样。
# created_at 用函数生成时间，保证每插入一条都取当时的时间，而不是程序启动的时间。
"""SQLAlchemy persistence models."""

from datetime import UTC, datetime

from sqlalchemy import Boolean, DateTime, String
from sqlalchemy.orm import Mapped, mapped_column

from todo_api.database import Base


# todos 表。id 由数据库分配；title 限制 200 字，和请求校验的上限一致。
class Todo(Base):
    __tablename__ = "todos"

    id: Mapped[int] = mapped_column(primary_key=True)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    done: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        # 必须是 lambda：如果直接写 datetime.now(UTC)，所有行都会共用类被加载时的那一个时间。
        default=lambda: datetime.now(UTC),
        nullable=False,
    )
