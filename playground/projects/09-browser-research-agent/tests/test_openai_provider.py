# 这个文件在学：OpenAI 兼容客户端在不联网时如何失败、重试和记账。
# 响应是测试里写好的。这里不导入 httpx，默认也不启动 Playwright。
# 缺少密钥时一次请求都不发。401 不重试，503 和超时才会再试。
# 供应商给了用量时 estimated 为假；没给时仍标成估算。密钥不能出现在异常文本里。

from __future__ import annotations

import ast
from pathlib import Path

import pytest

from browser_agent.errors import ConfigurationError, ExecutionTimeout, ProviderError
from browser_agent.llm import ModelProvider, OpenAICompatibleProvider

SECRET = "sk-test-secret-value"
ROOT = Path(__file__).resolve().parents[1]


class ScriptedResponse:
    def __init__(self, status_code: int, payload: object, headers: dict[str, str] | None = None) -> None:
        self.status_code = status_code
        self.headers = headers or {}
        self._payload = payload

    def json(self) -> object:
        if isinstance(self._payload, Exception):
            raise self._payload
        return self._payload


class ScriptedTransport:
    def __init__(self, responses: list[object]) -> None:
        self._responses = list(responses)
        self.calls: list[dict[str, object]] = []

    def post(
        self,
        url: str,
        *,
        headers: dict[str, str],
        payload: dict[str, object],
        timeout: float,
    ) -> ScriptedResponse:
        self.calls.append({"url": url, "headers": dict(headers), "payload": payload, "timeout": timeout})
        item = self._responses.pop(0)
        if isinstance(item, Exception):
            raise item
        assert isinstance(item, ScriptedResponse)
        return item


def _provider(
    transport: ScriptedTransport,
    **overrides: object,
) -> tuple[OpenAICompatibleProvider, list[float]]:
    sleeps: list[float] = []
    settings: dict[str, object] = {
        "api_key": SECRET,
        "base_url": "https://example.invalid/v1",
        "model": "gpt-test",
        "timeout_seconds": 5,
        "max_retries": 2,
        "transport": transport,
        "env": {},
        "sleep": sleeps.append,
    }
    settings.update(overrides)
    provider = OpenAICompatibleProvider(**settings)  # type: ignore[arg-type]
    return provider, sleeps


def _ok(content: str = "pong", usage: dict[str, int] | None = None, tool_calls: list[object] | None = None) -> ScriptedResponse:
    message: dict[str, object] = {"role": "assistant", "content": content}
    if tool_calls is not None:
        message["content"] = None
        message["tool_calls"] = tool_calls
    body: dict[str, object] = {"choices": [{"message": message}]}
    if usage is not None:
        body["usage"] = usage
    return ScriptedResponse(200, body)


# 读 llm.py 的语法树。文件被导入时，最外层不能出现 import httpx。
def test_llm_module_does_not_import_httpx_at_import_time() -> None:
    tree = ast.parse((ROOT / "browser_agent" / "llm.py").read_text(encoding="utf-8"))
    for node in tree.body:
        names: set[str] = set()
        if isinstance(node, ast.Import):
            names = {alias.name.split(".")[0] for alias in node.names}
        elif isinstance(node, ast.ImportFrom) and node.module:
            names = {node.module.split(".")[0]}
        assert "httpx" not in names


# 环境里没有密钥时立刻配置失败。假传输的 calls 必须仍是空列表。
def test_missing_credentials_raise_before_any_request() -> None:
    transport = ScriptedTransport([_ok()])
    with pytest.raises(ConfigurationError, match="LLM_API_KEY"):
        OpenAICompatibleProvider(env={}, transport=transport)
    assert transport.calls == []


# 成功时要把工具列表传出去，并记下供应商返回的 token。密钥只放在请求头。
def test_success_passes_tools_and_records_vendor_usage() -> None:
    tool_calls = [{"id": "call_read", "type": "function", "function": {"name": "read_file", "arguments": "{}"}}]
    transport = ScriptedTransport([_ok(usage={"prompt_tokens": 3, "completion_tokens": 4, "total_tokens": 7}, tool_calls=tool_calls)])
    provider, _sleeps = _provider(transport)
    assert isinstance(provider, ModelProvider)
    tools = [{"type": "function", "function": {"name": "read_file"}}]
    message = provider.complete([{"role": "user", "content": "hi"}], tools=tools)
    assert message["tool_calls"] == tool_calls
    assert provider.last_meta is not None
    assert provider.last_meta.provider == "openai-compatible"
    assert provider.last_meta.attempts == 1
    assert provider.last_meta.usage.estimated is False
    assert provider.last_meta.usage.total_tokens == 7
    call = transport.calls[0]
    assert call["url"] == "https://example.invalid/v1/chat/completions"
    assert call["payload"]["tools"] == tools
    assert SECRET not in str(call["payload"])
    headers = call["headers"]
    assert isinstance(headers, dict)
    assert headers["Authorization"] == f"Bearer {SECRET}"
    assert SECRET not in str(provider.last_meta)


# 响应里没有 usage 字段时，用量仍标成估算，estimated 为真。
def test_missing_usage_stays_an_estimate() -> None:
    transport = ScriptedTransport([_ok()])
    provider, _sleeps = _provider(transport)
    provider.complete([{"role": "user", "content": "hi"}])
    assert provider.last_meta is not None
    assert provider.last_meta.usage.estimated is True


# 401 只请求一次，不睡眠重试。抛出的错误文本里不能带出密钥。
def test_unauthorized_is_not_retried_and_hides_the_key() -> None:
    transport = ScriptedTransport([ScriptedResponse(401, {"error": SECRET})])
    provider, sleeps = _provider(transport)
    with pytest.raises(ProviderError, match="provider HTTP 401") as caught:
        provider.complete([{"role": "user", "content": "hi"}])
    assert SECRET not in str(caught.value)
    assert len(transport.calls) == 1
    assert sleeps == []
    assert provider.last_meta is None


# 先收到 503，再收到带用量的成功。尝试次数是 2，并等待 0.25 秒。
def test_server_error_retries_then_keeps_vendor_usage() -> None:
    transport = ScriptedTransport(
        [
            ScriptedResponse(503, {"error": "busy"}),
            _ok(usage={"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2}),
        ]
    )
    provider, sleeps = _provider(transport)
    provider.complete([{"role": "user", "content": "hi"}])
    assert provider.last_meta is not None
    assert provider.last_meta.attempts == 2
    assert provider.last_meta.usage.estimated is False
    assert sleeps == [0.25]


# 服务端要求 30 秒后再试，客户端把等待封顶成 8 秒。
def test_retry_after_is_capped() -> None:
    transport = ScriptedTransport(
        [
            ScriptedResponse(429, {"error": "slow"}, headers={"Retry-After": "30"}),
            _ok(usage={"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2}),
        ]
    )
    provider, sleeps = _provider(transport)
    provider.complete([{"role": "user", "content": "hi"}])
    assert sleeps == [8.0]


# 第一次超时后重试成功。元数据里的尝试次数应为 2。
def test_timeout_retries_then_succeeds() -> None:
    transport = ScriptedTransport(
        [
            ExecutionTimeout("provider timed out"),
            _ok(usage={"prompt_tokens": 2, "completion_tokens": 2, "total_tokens": 4}),
        ]
    )
    provider, _sleeps = _provider(transport)
    provider.complete([{"role": "user", "content": "hi"}])
    assert provider.last_meta is not None
    assert provider.last_meta.attempts == 2


# 超时次数用完后必须继续抛出超时，不能编一条成功的助手消息。
def test_timeout_is_exhausted_without_a_fake_success() -> None:
    transport = ScriptedTransport([ExecutionTimeout("provider timed out")] * 3)
    provider, _sleeps = _provider(transport, max_retries=2)
    with pytest.raises(ExecutionTimeout, match="provider timed out"):
        provider.complete([{"role": "user", "content": "hi"}])
    assert len(transport.calls) == 3
    assert provider.last_meta is None


# 消息缺少 role 时，在调用传输层之前失败，calls 仍是空列表。
def test_malformed_messages_do_not_call_transport() -> None:
    transport = ScriptedTransport([_ok()])
    provider, _sleeps = _provider(transport)
    with pytest.raises(ConfigurationError):
        provider.complete([{"content": "hi"}])
    assert transport.calls == []
