# 规定聊天接口的请求和响应字段，并在进业务层前拦住空消息和超长文本。
# session_id 可以不传：第一次说话由服务端分配会话，之后客户端把它带回来。
# 请求和响应分成两个模型，是因为响应里一定有会话编号、回复和模型名，请求里则没有。
# 长度上限是为了防止一条消息把上下文预算和日志都撑爆。
"""HTTP request and response schemas."""

from pydantic import BaseModel, Field


# 一轮用户输入。session_id 为空表示新会话；message 至少 1 个字符。
class ChatRequest(BaseModel):
    """One user turn."""

    session_id: str | None = Field(default=None, min_length=1, max_length=128)
    message: str = Field(min_length=1, max_length=20_000)


# 一轮已经完成的回复。流式接口最后的 done 事件也会带上同样的会话编号和模型名。
class ChatResponse(BaseModel):
    """Completed assistant turn."""

    session_id: str
    reply: str
    model: str
