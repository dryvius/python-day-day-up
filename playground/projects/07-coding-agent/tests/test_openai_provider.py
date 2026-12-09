# 这个文件用脚本传输层代替真实 HTTP，锁住重试、用量和密钥处理。
# 默认不访问网络：地址是 example.invalid，请求只进内存里的 ScriptedTransport。
# 缺密钥不发请求：没有 LLM_API_KEY 时在构造阶段抛错，传输层调用次数是 0。
# 响应里没有 usage 时，用量只能是估算，不能填一套假的厂商计数。
from __future__ import annotations

import ast
from pathlib import Path

import pytest

from coding_agent.errors import ConfigurationError, ExecutionTimeout, ProviderError
from coding_agent.llm import ModelProvider, OpenAICompatibleProvider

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


# 防止 llm.py 在顶层 import httpx，导致没装可选包时连默认测试都导入失败。
def test_llm_module_does_not_import_httpx_at_import_time() -> None:
    tree = ast.parse((ROOT / "coding_agent" / "llm.py").read_text(encoding="utf-8"))
    for node in tree.body:
        names: set[str] = set()
        if isinstance(node, ast.Import):
            names = {alias.name.split(".")[0] for alias in node.names}
        elif isinstance(node, ast.ImportFrom) and node.module:
            names = {node.module.split(".")[0]}
        assert "httpx" not in names


# 防止没配 LLM_API_KEY 时仍然发出请求。缺密钥不发请求，calls 必须是空的。
def test_missing_credentials_raise_before_any_request() -> None:
    transport = ScriptedTransport([_ok()])
    with pytest.raises(ConfigurationError, match="LLM_API_KEY"):
        OpenAICompatibleProvider(env={}, transport=transport)
    assert transport.calls == []


# 防止工具列表没传给接口，或厂商返回的 usage 被标成估算。
# 密钥只能出现在 Authorization 头里，不能进请求体或用量记录。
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


# 防止响应里没有 usage 时被填成厂商计数。这时只能标成估算。
def test_missing_usage_stays_an_estimate() -> None:
    transport = ScriptedTransport([_ok()])
    provider, _sleeps = _provider(transport)
    provider.complete([{"role": "user", "content": "hi"}])
    assert provider.last_meta is not None
    assert provider.last_meta.usage.estimated is True


# 防止 401 被当成临时错误重试，或把密钥写进异常文本。失败后也不能留下 last_meta。
def test_unauthorized_is_not_retried_and_hides_the_key() -> None:
    transport = ScriptedTransport([ScriptedResponse(401, {"error": SECRET})])
    provider, sleeps = _provider(transport)
    with pytest.raises(ProviderError, match="provider HTTP 401") as caught:
        provider.complete([{"role": "user", "content": "hi"}])
    assert SECRET not in str(caught.value)
    assert len(transport.calls) == 1
    assert sleeps == []
    assert provider.last_meta is None


# 防止 503 不重试，或重试成功后仍把第二次的厂商用量标成估算。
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


# 防止照着 Retry-After 里的 30 秒睡满。等待必须被封顶。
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


# 防止一次超时就放弃。允许重试时，下一次成功要把尝试次数记成 2。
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


# 防止重试耗尽后伪造一次成功。超时必须原样抛出，且不能留下用量记录。
def test_timeout_is_exhausted_without_a_fake_success() -> None:
    transport = ScriptedTransport([ExecutionTimeout("provider timed out")] * 3)
    provider, _sleeps = _provider(transport, max_retries=2)
    with pytest.raises(ExecutionTimeout, match="provider timed out"):
        provider.complete([{"role": "user", "content": "hi"}])
    assert len(transport.calls) == 3
    assert provider.last_meta is None


# 防止消息格式错误时仍然打到传输层。配置错误发生前，calls 必须是空的。
def test_malformed_messages_do_not_call_transport() -> None:
    transport = ScriptedTransport([_ok()])
    provider, _sleeps = _provider(transport)
    with pytest.raises(ConfigurationError):
        provider.complete([{"content": "hi"}])
    assert transport.calls == []
