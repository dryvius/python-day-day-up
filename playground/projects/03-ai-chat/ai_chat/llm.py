# 模型调用的统一接口：业务层只认 complete，不关心背后是假模型还是真实 HTTP。
# FakeLLM 不联网、答案可预测，本地开发和自动化测试都用它，避免依赖外部账号。
# OpenAICompatibleLLM 面向“聊天补全”这种常见 HTTP 形状，并只对临时故障重试。
# 无论哪一种实现，返回值都收成同一条 assistant 消息，后面的代码不用分情况解析。
"""LLM adapter contract and deterministic fake."""

import asyncio
from collections.abc import Mapping, Sequence
from typing import Protocol

import httpx

from ai_chat.types import ChatMessage


# Protocol 只规定要有哪些方法。只要对象长得像它，就能交给 ChatService，不必继承这个类。
class LLMClient(Protocol):
    """Provider-independent completion contract."""

    model: str

    # 传入已经打包好的消息，返回一条助手回复。tools 和额外参数允许不同供应商使用。
    async def complete(
        self,
        messages: Sequence[ChatMessage],
        tools: Sequence[Mapping[str, object]] | None = None,
        **kwargs: object,
    ) -> ChatMessage:
        """Return one canonical assistant message."""


# 离线假模型：回复内容由最后一条用户消息决定，同样的输入永远得到同样的输出。
class FakeLLM:
    """Deterministic offline LLM used by local development and CI."""

    # last_messages 留下实际收到的提示词，测试可以断言历史有没有被打包进去。
    def __init__(self, model: str = "fake-chat-v1") -> None:
        self.model = model
        self.last_messages: list[ChatMessage] = []

    # 签名和真实客户端保持一致。tools、kwargs 这里用不到，删掉是为了标明“故意不用”。
    async def complete(
        self,
        messages: Sequence[ChatMessage],
        tools: Sequence[Mapping[str, object]] | None = None,
        **kwargs: object,
    ) -> ChatMessage:
        """Reply to the latest user message and retain input for assertions."""

        del tools, kwargs
        self.last_messages = list(messages)
        user_messages = [
            message["content"] for message in messages if message["role"] == "user"
        ]
        # 没有用户消息时回复空内容的前缀，而不是因为列表为空而抛错。
        latest = user_messages[-1] if user_messages else ""
        previous_turns = max(0, len(user_messages) - 1)
        suffix = f"（已参考 {previous_turns} 轮历史）" if previous_turns else ""
        return {"role": "assistant", "content": f"FakeLLM 回复：{latest}{suffix}"}


# 调用兼容 OpenAI 聊天接口的服务。超时、重试次数由配置决定，不在业务代码里写死。
class OpenAICompatibleLLM:
    """Minimal OpenAI-compatible HTTP adapter with bounded retries."""

    # client 可以外面传入，测试就能换成假的 HTTP 客户端；不传就自己创建一个。
    def __init__(
        self,
        *,
        base_url: str,
        api_key: str,
        model: str,
        timeout_seconds: float,
        max_retries: int,
        client: httpx.AsyncClient | None = None,
    ) -> None:
        self.model = model
        # 去掉末尾斜杠再拼接，避免配置写成 .../v1/ 时出现双斜杠。
        self._endpoint = f"{base_url.rstrip('/')}/chat/completions"
        self._api_key = api_key
        self._timeout = httpx.Timeout(timeout_seconds)
        self._max_retries = max_retries
        self._client = client

    # 把供应商五花八门的 JSON 收成我们自己的消息。形状不对就立刻失败，不把残缺内容当成回复。
    async def complete(
        self,
        messages: Sequence[ChatMessage],
        tools: Sequence[Mapping[str, object]] | None = None,
        **kwargs: object,
    ) -> ChatMessage:
        payload: dict[str, object] = {
            "model": self.model,
            "messages": list(messages),
            **kwargs,
        }
        # 没传工具时不要在请求里放空的 tools，有些服务会因此改变回复行为。
        if tools is not None:
            payload["tools"] = list(tools)

        response = await self._post_with_retry(payload)
        body: object = response.json()
        if not isinstance(body, dict):
            raise TypeError("provider response must be an object")
        choices = body.get("choices")
        # 没有候选回复时不能猜内容，否则会把错误的空结果存进会话历史。
        if not isinstance(choices, list) or not choices:
            raise ValueError("provider response has no choices")
        first_choice = choices[0]
        if not isinstance(first_choice, dict):
            raise TypeError("provider choice must be an object")
        message = first_choice.get("message")
        if not isinstance(message, dict):
            raise TypeError("provider choice has no message")
        content = message.get("content")
        if not isinstance(content, str) or not content:
            raise ValueError("provider message content must be non-empty")
        return {"role": "assistant", "content": content}

    # 只重试“过一会儿可能好”的失败：超时、断网、限流 429、服务端 5xx。
    # 400 这类请求本身有问题的状态不重试，否则会把同一份错误请求重复打出去。
    async def _post_with_retry(self, payload: dict[str, object]) -> httpx.Response:
        # 客户端是自己创建的才负责关闭；测试传进来的客户端不能在这里关掉。
        owned_client = self._client is None
        client = self._client or httpx.AsyncClient()
        try:
            for attempt in range(self._max_retries + 1):
                try:
                    response = await client.post(
                        self._endpoint,
                        headers={
                            "Authorization": f"Bearer {self._api_key}",
                            "Content-Type": "application/json",
                        },
                        json=payload,
                        timeout=self._timeout,
                    )
                    if response.status_code != 429 and response.status_code < 500:
                        response.raise_for_status()
                        return response
                except (httpx.TimeoutException, httpx.NetworkError):
                    # 最后一次仍失败就把原异常抛出去，调用方能看到是超时还是网络错误。
                    if attempt >= self._max_retries:
                        raise
                else:
                    # 能走到这里，说明收到的是 429 或 5xx。次数用尽后抛出对应的 HTTP 错误。
                    if attempt >= self._max_retries:
                        response.raise_for_status()
                # 等待时间按 0.25、0.5、1 秒拉长，避免服务已经过载时立刻再打。
                await asyncio.sleep(0.25 * (2**attempt))
        finally:
            if owned_client:
                await client.aclose()
        raise RuntimeError("provider retry loop exhausted")
