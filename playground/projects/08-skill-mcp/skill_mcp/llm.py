# 技能项目（Project 8）复用同一套补全契约，让选技能和拒工具的循环也能记下用量。
# Fake 用量仍是字符估算，estimated 为真；技能是否允许某个工具，不靠这段数字决定。
# 缺少密钥就不会构造出可发请求的客户端，技能演示因此可以完全离线。
# httpx 只在技能项目的传输函数内部导入，解析 SKILL.md 的路径不会去加载它。
# 这里不判断技能权限，也不读取 stdio 角色。

"""Model provider contract for the skill project.

The same shapes live in Project 7 and Project 9. Fake usage is a character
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

from skill_mcp.errors import ConfigurationError, ExecutionTimeout, ProviderError


# 技能循环记下的一次用量。假模型路径把 estimated 标成真，提醒读者这不是账单。
@dataclass(frozen=True)
class TokenUsage:
    input_tokens: int
    output_tokens: int
    total_tokens: int
    estimated: bool


# 技能项目一次补全的旁证：提供方、模型、用量、耗时和尝试次数。
@dataclass(frozen=True)
class CompletionMeta:
    provider: str
    model: str
    usage: TokenUsage
    latency_ms: int
    attempts: int


# 技能循环眼里的模型。假模型和可选的真实客户端都按这个形状接上。
@runtime_checkable
class ModelProvider(Protocol):
    model: str
    last_meta: CompletionMeta | None

    # 给消息，拿回一条助手消息。技能循环用它决定读文件还是申请 shell。
    def complete(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None = None,
        **kwargs: Any,
    ) -> dict[str, Any]:
        """Return one assistant message."""


# 技能项目在调用模型前先丢掉形状不对的对话，并记下开始时刻。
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


# 技能循环只接受带正文或工具调用的助手消息，其他形状视为提供方失败。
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


# 技能项目的 Fake 用量：大约四个字符算一个 token，并标明是估算不是账单。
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


# 为技能项目的假模型补元数据。提供方固定是 fake，用量来自字符估算。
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


# 技能项目可选联网时看到的响应表面：状态码、响应头和正文解析。
class ChatHttpResponse(Protocol):
    status_code: int
    headers: Mapping[str, str]

    # 取出解码后的响应体。技能循环本身不在这里解析权限。
    def json(self) -> object:
        """Return the decoded response body."""


# 可替换的发送方式。测试技能客户端时可以塞入假传输，不必真的联网。
class HttpTransport(Protocol):
    # 发送一次 JSON POST。技能选择和角色判断都不经过这个方法。
    def post(
        self,
        url: str,
        *,
        headers: dict[str, str],
        payload: dict[str, object],
        timeout: float,
    ) -> ChatHttpResponse:
        """Send one JSON POST."""


# 技能项目的默认同步传输。文件被导入时还不会加载联网库。
class HttpxTransport:
    """Sync httpx transport. The import stays inside the method."""

    def __init__(self, client: Any | None = None) -> None:
        self._client = client

    # 只有技能项目真的发模型请求时才导入 httpx。
    def post(
        self,
        url: str,
        *,
        headers: dict[str, str],
        payload: dict[str, object],
        timeout: float,
    ) -> ChatHttpResponse:
        import httpx  # 技能项目的 httpx 只在这个函数内部导入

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


# 把第三方响应收成技能项目自己的小对象，避免类型漏到工具循环外面。
class _HttpxChatResponse:
    def __init__(self, response: Any) -> None:
        self.status_code = int(response.status_code)
        self.headers = {str(key): str(value) for key, value in response.headers.items()}
        self._response = response

    # 解析响应体。解析失败会在上层变成提供方错误。
    def json(self) -> object:
        return self._response.json()


# 技能项目可选的真实客户端。教学循环默认仍用 FakeLLM，除非调用方显式换上它。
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
            raise ConfigurationError("LLM_API_KEY is required")  # 技能项目缺少密钥就不会发请求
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

    # 技能项目发起一次真实补全。角色和技能允许列表不在这次请求里决定。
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


# 从聊天正文取出第一条助手消息，供技能循环读取工具调用。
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


# 技能项目优先用供应商给的 token 数；没有时才退回带 estimated 标记的估算。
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
