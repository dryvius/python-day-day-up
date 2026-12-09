# 编程助手（Project 7）在这里约定一次补全长什么样：消息进去，一条助手消息出来。
# Fake 用量按大约四个字符一个 token 估算，estimated 保持为真，不能当成账单。
# 缺少密钥、基址或模型名时，兼容客户端在构造时就失败，不会向模型地址发请求。
# httpx 只在真正发请求的函数内部导入，只读仓库、跑测试的离线路径不必安装它。
# 这个文件不执行写文件或 shell，也不保存会话。

"""Model provider contract for the coding agent.

The same shapes live in Project 8 and Project 9. Fake usage is a character
estimate, so ``estimated`` stays true. OpenAICompatibleProvider talks HTTP only
after a key, base URL, and model are present. httpx is imported inside that
transport so the offline path does not need the live extra.
"""

from __future__ import annotations

import json
import os
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any, Protocol, runtime_checkable

from coding_agent.errors import ConfigurationError, ExecutionTimeout, ProviderError


# 编程助手记下的一次用量。Fake 路径把 estimated 标成真，表示这是估算不是供应商账单。
@dataclass(frozen=True)
class TokenUsage:
    input_tokens: int
    output_tokens: int
    total_tokens: int
    estimated: bool


# 编程助手一次补全的旁证：哪个提供方、哪个模型、用量、耗时、尝试了几次。
@dataclass(frozen=True)
class CompletionMeta:
    provider: str
    model: str
    usage: TokenUsage
    latency_ms: int
    attempts: int


# 编程助手眼里的模型：只要能按这组方法补全，假模型和真客户端都能接上。
@runtime_checkable
class ModelProvider(Protocol):
    model: str
    last_meta: CompletionMeta | None

    # 给一组消息，拿回一条助手消息。工具定义是可选的。
    def complete(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None = None,
        **kwargs: Any,
    ) -> dict[str, Any]:
        """Return one assistant message."""


# 编程助手在问模型之前先检查消息是不是列表，以及每条有没有角色。
# 通过后才记下开始时间，后面用来算这次补全花了多久。
def prepare_messages(messages: object) -> tuple[list[dict[str, Any]], float]:
    """Reject malformed chats before a provider looks at them."""
    if not isinstance(messages, list):
        raise ConfigurationError("messages must be a list")
    checked: list[dict[str, Any]] = []
    for index, item in enumerate(messages):
        if not isinstance(item, dict):
            raise ConfigurationError(f"message {index} must be an object")
        role = item.get("role")
        if not isinstance(role, str) or role == "":
            raise ConfigurationError(f"message {index} needs a role")
        checked.append(item)
    return checked, time.perf_counter()


# 编程助手的工具循环只接受“助手”这一条消息，并且要有正文或工具调用。
def require_assistant_message(response: object) -> dict[str, Any]:
    """Accept the assistant dict used by the existing tool loop."""
    if not isinstance(response, dict) or response.get("role") != "assistant":
        raise ProviderError("provider response must be an assistant message")
    content = response.get("content")
    tool_calls = response.get("tool_calls")
    if content is None and not tool_calls:
        raise ProviderError("assistant message needs content or tool_calls")
    if content is not None and not isinstance(content, str):
        raise ProviderError("assistant content must be a string")
    if tool_calls is not None and not isinstance(tool_calls, list):
        raise ProviderError("tool_calls must be a list")
    return response


# 编程助手的 Fake 用量：大约四个字符算一个 token，并标明这是估算，不是账单。
def estimate_usage(messages: list[dict[str, Any]], response: dict[str, Any]) -> TokenUsage:
    """Count roughly four characters as one token. This is not billed usage."""
    prompt = json.dumps(messages, ensure_ascii=False)
    completion = json.dumps(response, ensure_ascii=False)
    input_tokens = _chars_to_tokens(prompt)
    output_tokens = _chars_to_tokens(completion)
    return TokenUsage(
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        total_tokens=input_tokens + output_tokens,
        estimated=True,
    )


# 给编程助手的假模型补一份元数据：提供方是 fake，用量来自上面的估算。
def record_fake_completion(
    *,
    model: str,
    messages: list[dict[str, Any]],
    response: dict[str, Any],
    started: float,
) -> CompletionMeta:
    assistant = require_assistant_message(response)
    elapsed_ms = int((time.perf_counter() - started) * 1000)
    return CompletionMeta(
        provider="fake",
        model=model,
        usage=estimate_usage(messages, assistant),
        latency_ms=max(0, elapsed_ms),
        attempts=1,
    )


def _chars_to_tokens(text: str) -> int:
    return max(1, (len(text) + 3) // 4)


# 编程助手看到的 HTTP 响应最小表面：状态码、响应头，以及把正文解析成对象。
class ChatHttpResponse(Protocol):
    status_code: int
    headers: Mapping[str, str]

    # 取出已解码的响应体。解析失败由调用方当成提供方错误。
    def json(self) -> object:
        """Return the decoded response body."""


# 编程助手可以换掉的发送方式。测试可以塞一个假传输，而不必真的联网。
class HttpTransport(Protocol):
    # 发送一次 JSON POST，并带回上面那种响应。
    def post(
        self,
        url: str,
        *,
        headers: dict[str, str],
        payload: dict[str, object],
        timeout: float,
    ) -> ChatHttpResponse:
        """Send one JSON POST."""


# 编程助手默认的同步传输。联网库不在文件顶部导入。
class HttpxTransport:
    """Sync httpx transport. The import stays inside the method."""

    def __init__(self, client: Any | None = None) -> None:
        self._client = client

    # 真正发请求时才导入 httpx。没有安装它的离线学习路径不会走到这里。
    def post(
        self,
        url: str,
        *,
        headers: dict[str, str],
        payload: dict[str, object],
        timeout: float,
    ) -> ChatHttpResponse:
        import httpx  # 编程助手的 httpx 只在这个函数内部导入

        owns_client = self._client is None
        client = httpx.Client() if owns_client else self._client
        try:
            try:
                response = client.post(url, headers=headers, json=payload, timeout=timeout)
            except httpx.TimeoutException as exc:
                raise ExecutionTimeout("provider timed out") from exc
            except httpx.HTTPError as exc:
                raise ProviderError("provider connection failed") from exc
        finally:
            if owns_client:
                client.close()
        return _HttpxChatResponse(response)


# 把 httpx 的响应收成编程助手自己的小对象，避免把第三方类型漏到外面。
class _HttpxChatResponse:
    def __init__(self, response: Any) -> None:
        self.status_code = int(response.status_code)
        self.headers = {str(key): str(value) for key, value in response.headers.items()}
        self._response = response

    # 把响应体解析成 Python 对象，供上面的补全逻辑读取。
    def json(self) -> object:
        return self._response.json()


# 编程助手可选的真实客户端。没人显式要求时，主循环仍然使用 FakeLLM。
class OpenAICompatibleProvider:
    """Sync OpenAI-compatible chat client. Agents keep using FakeLLM unless asked."""

    def __init__(
        self,
        *,
        api_key: str | None = None,
        base_url: str | None = None,
        model: str | None = None,
        timeout_seconds: float = 30.0,
        max_retries: int = 2,
        transport: HttpTransport | None = None,
        env: Mapping[str, str] | None = None,
        sleep: Callable[[float], None] | None = None,
    ) -> None:
        source = os.environ if env is None else env
        resolved_key = _setting(api_key, source, "LLM_API_KEY")
        resolved_url = _setting(base_url, source, "LLM_BASE_URL")
        resolved_model = _setting(model, source, "LLM_MODEL")
        if resolved_key is None:
            raise ConfigurationError("LLM_API_KEY is required")  # 编程助手缺少密钥就不会发请求
        if resolved_url is None:
            raise ConfigurationError("LLM_BASE_URL is required")
        if resolved_model is None:
            raise ConfigurationError("LLM_MODEL is required")
        if timeout_seconds <= 0:
            raise ConfigurationError("timeout_seconds must be positive")
        if max_retries < 0:
            raise ConfigurationError("max_retries must be zero or positive")
        self.model = resolved_model
        self._api_key = resolved_key
        self._endpoint = resolved_url.rstrip("/") + "/chat/completions"
        self._timeout = timeout_seconds
        self._max_retries = max_retries
        self._transport = transport
        self._sleep = time.sleep if sleep is None else sleep
        self.last_meta: CompletionMeta | None = None

    # 编程助手发起一次真实补全：先检查消息，再重试发送，最后只返回助手消息。
    def complete(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None = None,
        **kwargs: Any,
    ) -> dict[str, Any]:
        del kwargs
        checked, started = prepare_messages(messages)
        if tools is not None and not isinstance(tools, list):
            raise ConfigurationError("tools must be a list")
        payload: dict[str, object] = {"model": self.model, "messages": checked}
        if tools is not None:
            payload["tools"] = tools
        body, attempts = self._post_with_retry(payload)
        assistant = assistant_from_chat_body(body)
        elapsed_ms = int((time.perf_counter() - started) * 1000)
        self.last_meta = CompletionMeta(
            provider="openai-compatible",
            model=self.model,
            usage=usage_from_body(body, checked, assistant),
            latency_ms=max(0, elapsed_ms),
            attempts=attempts,
        )
        return assistant

    def _post_with_retry(self, payload: dict[str, object]) -> tuple[dict[str, Any], int]:
        transport = self._transport or HttpxTransport()
        headers = {
            "Authorization": f"Bearer {self._api_key}",
            "Content-Type": "application/json",
        }
        last_timeout: ExecutionTimeout | None = None
        for attempt in range(self._max_retries + 1):
            try:
                response = transport.post(
                    self._endpoint,
                    headers=headers,
                    payload=payload,
                    timeout=self._timeout,
                )
            except ExecutionTimeout as exc:
                last_timeout = exc
                if attempt >= self._max_retries:
                    raise
                self._sleep(_retry_delay(attempt, {}))
                continue
            if response.status_code == 200:
                return _json_object(response), attempt + 1
            if _retryable_status(response.status_code) and attempt < self._max_retries:
                self._sleep(_retry_delay(attempt, response.headers))
                continue
            raise ProviderError(f"provider HTTP {response.status_code}")
        raise last_timeout or ExecutionTimeout("provider timed out")


# 从聊天接口的正文里取出第一条助手消息，连同工具调用一起交给编程助手循环。
def assistant_from_chat_body(body: object) -> dict[str, Any]:
    """Copy the first assistant message, including tool_calls, out of a chat body."""
    if not isinstance(body, dict):
        raise ProviderError("provider response must be an object")
    choices = body.get("choices")
    if not isinstance(choices, list) or not choices or not isinstance(choices[0], dict):
        raise ProviderError("provider response has no choices")
    message = choices[0].get("message")
    if not isinstance(message, dict) or message.get("role", "assistant") != "assistant":
        raise ProviderError("provider choice has no assistant message")
    content = message.get("content")
    tool_calls = message.get("tool_calls")
    assistant: dict[str, Any] = {
        "role": "assistant",
        "content": content if isinstance(content, str) else None,
    }
    if isinstance(tool_calls, list):
        assistant["tool_calls"] = tool_calls
    return require_assistant_message(assistant)


# 编程助手优先相信供应商返回的 token 数；缺了才退回带标记的估算。
def usage_from_body(
    body: dict[str, Any],
    messages: list[dict[str, Any]],
    assistant: dict[str, Any],
) -> TokenUsage:
    """Prefer vendor token counts. Fall back to a labeled estimate when they are absent."""
    raw = body.get("usage")
    if isinstance(raw, dict):
        input_tokens = _api_token_count(raw.get("prompt_tokens"))
        output_tokens = _api_token_count(raw.get("completion_tokens"))
        total_tokens = _api_token_count(raw.get("total_tokens"))
        if input_tokens is not None and output_tokens is not None and total_tokens is not None:
            return TokenUsage(
                input_tokens=input_tokens,
                output_tokens=output_tokens,
                total_tokens=total_tokens,
                estimated=False,
            )
    return estimate_usage(messages, assistant)


def _setting(explicit: str | None, env: Mapping[str, str], name: str) -> str | None:
    value = explicit if explicit is not None else env.get(name)
    if value is None:
        return None
    stripped = value.strip()
    if stripped == "":
        return None
    return stripped


def _api_token_count(value: object) -> int | None:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        return None
    return value


def _retryable_status(status_code: int) -> bool:
    return status_code == 429 or status_code >= 500


def _retry_delay(attempt: int, headers: Mapping[str, str]) -> float:
    raw = headers.get("Retry-After", headers.get("retry-after"))
    if isinstance(raw, str):
        try:
            parsed = float(raw)
        except ValueError:
            parsed = -1.0
        if parsed >= 0:
            return min(parsed, 8.0)
    return min(0.25 * (2**attempt), 8.0)


def _json_object(response: ChatHttpResponse) -> dict[str, Any]:
    try:
        body = response.json()
    except ValueError as exc:
        raise ProviderError("provider response is not JSON") from exc
    if not isinstance(body, dict):
        raise ProviderError("provider response must be an object")
    return body
