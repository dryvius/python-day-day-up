# 待办的业务操作：增删改查都在这里，不出现状态码和 URL。
# 路由层负责 HTTP，这一层只面对数据库会话和已经校验过的数据。
# 找不到记录时抛普通异常，让调用方决定怎么展示，而不是在这里绑定某一种接口。
# 写操作都是改完就 commit；需要把数据库生成的字段读回来时再 refresh。
"""Todo business operations isolated from HTTP routing."""

from sqlalchemy import select
from sqlalchemy.orm import Session

from todo_api.models import Todo
from todo_api.schemas import TodoCreate, TodoUpdate


# 用待办 id 说明是哪一条不存在。消息给路由层放到 404 的 detail 里。
class TodoNotFoundError(Exception):
    # 把缺失的 id 写进异常消息，路由层可以直接把它当成 404 的说明，不必再查一次。
    def __init__(self, todo_id: int) -> None:
        super().__init__(f"Todo {todo_id} 不存在")


# 插入一条待办。commit 之后 refresh，才能拿到数据库填上的 id 和 created_at。
def create_todo(session: Session, payload: TodoCreate) -> Todo:
    todo = Todo(**payload.model_dump())
    session.add(todo)
    session.commit()
    session.refresh(todo)
    return todo


# 按 id 升序列出，顺序不跟着插入的物理位置变。done 为 None 时不加过滤条件。
def list_todos(session: Session, done: bool | None = None) -> list[Todo]:
    statement = select(Todo).order_by(Todo.id)
    if done is not None:
        statement = statement.where(Todo.done.is_(done))
    return list(session.scalars(statement))


# 按主键取一条。session.get 找不到时返回 None，这里统一变成业务异常。
def get_todo(session: Session, todo_id: int) -> Todo:
    todo = session.get(Todo, todo_id)
    if todo is None:
        raise TodoNotFoundError(todo_id)
    return todo


# 只更新客户端真正提交了的字段。没传的字段保持数据库里的原值。
def update_todo(session: Session, todo_id: int, payload: TodoUpdate) -> Todo:
    todo = get_todo(session, todo_id)
    # exclude_unset 丢掉“请求里没出现”的字段；exclude_none 再丢掉显式的 null，避免把标题清空。
    for field, value in payload.model_dump(exclude_unset=True, exclude_none=True).items():
        setattr(todo, field, value)
    session.commit()
    session.refresh(todo)
    return todo


# 先确认这条存在，再删除。不存在就和查询一样抛 TodoNotFoundError，而不是静默成功。
def delete_todo(session: Session, todo_id: int) -> None:
    todo = get_todo(session, todo_id)
    session.delete(todo)
    session.commit()
