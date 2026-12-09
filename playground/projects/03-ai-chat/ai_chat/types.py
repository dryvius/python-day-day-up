# 对话消息的公共形状：每条消息只有角色和正文，后面的模块都按这个字典来传递。
# 用 TypedDict 而不是普通类，是因为发给模型的就是这种字典，运行时不必再转一次。
# role 只允许四种，写错角色会在类型检查时被发现，而不是等到请求发出去。
# 这个文件不负责裁剪上下文，也不负责调用模型，只约定数据长什么样。
"""Shared message types."""

from typing import Literal, TypedDict


# system 是规则，user 是用户，assistant 是模型，tool 是工具返回的结果。
class ChatMessage(TypedDict):
    """Canonical chat message."""

    role: Literal["system", "user", "assistant", "tool"]
    content: str
