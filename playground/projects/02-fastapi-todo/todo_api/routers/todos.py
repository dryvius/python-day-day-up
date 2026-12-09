# 待办的 HTTP 层：把 URL 和状态码翻译成对 service 的调用，自己不写查询。
# 整个路由都要求 API Key，所以下面每个函数不用再重复检查密钥。
# 业务层说“找不到”时，这里才把它变成 HTTP 404，service 就不必依赖 FastAPI。
# 路径前缀 /v1 是为了以后改接口时能并行保留旧版本。
"""Thin HTTP adapter for Todo operations."""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy.orm import Session

from todo_api.database import get_db
from todo_api.deps import require_api_key
from todo_api.schemas import TodoCreate, TodoRead, TodoUpdate
from todo_api.services import todo_service

router = APIRouter(
    prefix="/v1/todos",
    tags=["todos"],
    # 挂在路由器上，这个前缀下的全部接口都会先跑密钥检查。
    dependencies=[Depends(require_api_key)],
)
DatabaseSession = Annotated[Session, Depends(get_db)]


# 业务异常只表达“没有这条待办”；状态码 404 是 HTTP 的说法，留在路由层转换。
def _not_found(error: todo_service.TodoNotFoundError) -> HTTPException:
    return HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(error))


# 创建成功返回 201 和完整的一条记录。id、创建时间是数据库生成的，所以要按返回模型再校验一次。
@router.post("", response_model=TodoRead, status_code=status.HTTP_201_CREATED)
def create_todo(payload: TodoCreate, session: DatabaseSession) -> TodoRead:
    return TodoRead.model_validate(todo_service.create_todo(session, payload))


# 列出待办。done 不传表示全部；传 true 或 false 才按完成状态过滤。
@router.get("", response_model=list[TodoRead])
def list_todos(
    session: DatabaseSession,
    done: Annotated[bool | None, Query()] = None,
) -> list[TodoRead]:
    return [TodoRead.model_validate(todo) for todo in todo_service.list_todos(session, done)]


# 按 id 取一条。找不到时把业务异常转成 404，并用 from 保留原来的错误原因。
@router.get("/{todo_id}", response_model=TodoRead)
def get_todo(todo_id: int, session: DatabaseSession) -> TodoRead:
    try:
        return TodoRead.model_validate(todo_service.get_todo(session, todo_id))
    except todo_service.TodoNotFoundError as error:
        raise _not_found(error) from error


# 局部更新：请求体里只出现的字段才会被改，具体取舍在 service 里做。
@router.patch("/{todo_id}", response_model=TodoRead)
def update_todo(todo_id: int, payload: TodoUpdate, session: DatabaseSession) -> TodoRead:
    try:
        return TodoRead.model_validate(todo_service.update_todo(session, todo_id, payload))
    except todo_service.TodoNotFoundError as error:
        raise _not_found(error) from error


# 删除成功没有响应体，所以用 204。仍然显式返回 Response，避免框架把 None 编成 JSON。
@router.delete("/{todo_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_todo(todo_id: int, session: DatabaseSession) -> Response:
    try:
        todo_service.delete_todo(session, todo_id)
    except todo_service.TodoNotFoundError as error:
        raise _not_found(error) from error
    return Response(status_code=status.HTTP_204_NO_CONTENT)
