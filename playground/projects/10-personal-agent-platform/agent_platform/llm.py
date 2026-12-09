# 学习路线：Project 10 · 模型接口只在本包里。FakeLLM 按脚本回答，不访问网络。
# 一次补全只能是最终回答，或恰好一个工具调用。脚本用完或形状不对就失败。
# 这里不持有工具表，也不能自己去执行工具。

"""Model messages for the personal-agent loop. FakeLLM stays offline."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Protocol

from agent_platform.errors import ProviderError

_TOOL_CALL_ID = re.compile(r"[A-Za-z0-9_-]{1,64}")


@dataclass(frozen=True)
class ToolCall:
    """One tool request. The loop assigns this id to the later observation."""

    tool_call_id: str
    name: str
    argument: str


@dataclass(frozen=True)
class AssistantMessage:
    """Either a final answer or a single tool call."""

    kind: str
    content: str = ""
    tool_call: ToolCall | None = None


class ModelProvider(Protocol):
    """The shape a later real provider must keep. This phase only ships FakeLLM."""

    def complete(self, messages: list[dict[str, str]]) -> AssistantMessage:
        """Return one assistant message."""


class FakeLLM:
    """Replay a script. An empty script or a bad message fails before any tool runs."""

    def __init__(self, script: list[AssistantMessage]) -> None:
        self._script = list(script)
        self.seen: list[list[dict[str, str]]] = []

    def complete(self, messages: list[dict[str, str]]) -> AssistantMessage:
        if not isinstance(messages, list) or any(not _message_ok(item) for item in messages):
            raise ProviderError("invalid_messages")
        if not self._script:
            raise ProviderError("script_exhausted")
        message = self._script.pop(0)
        _require_assistant(message)
        self.seen.append(list(messages))
        return message


def final_message(content: str) -> AssistantMessage:
    return AssistantMessage(kind="final", content=content)


def tool_message(tool_call_id: str, name: str, argument: str) -> AssistantMessage:
    return AssistantMessage(
        kind="tool_call",
        content="",
        tool_call=ToolCall(tool_call_id=tool_call_id, name=name, argument=argument),
    )


def _message_ok(item: object) -> bool:
    return isinstance(item, dict) and isinstance(item.get("role"), str) and isinstance(item.get("content"), str)


def _require_assistant(message: AssistantMessage) -> None:
    if message.kind == "final":
        if message.tool_call is not None or not isinstance(message.content, str) or message.content == "":
            raise ProviderError("invalid_assistant_message")
        return
    if message.kind != "tool_call":
        raise ProviderError("invalid_assistant_message")
    call = message.tool_call
    if message.content != "" or call is None:
        raise ProviderError("invalid_assistant_message")
    if not isinstance(call.name, str) or call.name == "" or not isinstance(call.argument, str):
        raise ProviderError("invalid_tool_call")
    if _TOOL_CALL_ID.fullmatch(call.tool_call_id) is None:
        raise ProviderError("invalid_tool_call")
