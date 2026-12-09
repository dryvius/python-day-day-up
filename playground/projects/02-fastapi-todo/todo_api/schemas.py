# 规定接口进出的 JSON 长什么样，并在进业务层之前把不合法的数据拦住。
# 创建、局部更新、返回给客户端，三种形状分开，因为它们允许的字段不一样。
# 例如更新时标题可以不传，创建时标题必须有；这个区别不能塞进同一个模型里含糊处理。
# 返回模型打开 from_attributes，才能直接拿数据库对象来生成 JSON。
"""Pydantic v2 request and response models."""

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


# 新建待办时客户端必须给标题，长度 1 到 200；没写 done 就当作还没完成。
class TodoCreate(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    done: bool = False


# 局部更新：没传的字段表示“保持原值”，所以默认是 None，而不是空字符串或 False。
# done 用 bool | None，才能区分“没改完成状态”和“明确改成未完成”。
class TodoUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=200)
    done: bool | None = None


# 返回给客户端的一条待办。id 和创建时间由数据库产生，不由客户端传入。
class TodoRead(BaseModel):
    id: int
    title: str
    done: bool
    created_at: datetime

    # 允许从 SQLAlchemy 对象的属性读取，而不要求先手工转成字典。
    model_config = ConfigDict(from_attributes=True)
