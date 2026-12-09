# 这个文件在学：OpenAI 兼容客户端怎样发请求、有限次重试，以及怎样避免把密钥写进错误里。
# 缺密钥时不会发请求。401 不重试；超时、429 和 5xx 会再试几次。
# 供应商返回的 usage 记为 estimated=false；没有 usage 时才按字符估算。
# 下面用假传输盖住这些分支，默认不打开网络。

from __future__ import annotations

import ast
from pathlib import Path

import pytest

from skill_mcp.errors import ConfigurationError, ExecutionTimeout, ProviderError
from skill_mcp.llm import ModelProvider, OpenAICompatibleProvider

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


# llm.py 在被 import 时不能顺带 import httpx，否则没装这个包的默认测试会失败。
def test_llm_module_does_not_import_httpx_at_import_time() -> None:
    tree = ast.parse((ROOT / "skill_mcp" / "llm.py").read_text(encoding="utf-8"))
    for node in tree.body:
        names: set[str] = set()
        if isinstance(node, ast.Import):
            names = {alias.name.split(".")[0] for alias in node.names}
        elif isinstance(node, ast.ImportFrom) and node.module:
            names = {node.module.split(".")[0]}
        assert "httpx" not in names


# 没给 API Key 时，构造客户端就抛 ConfigurationError，假传输的调用次数仍是 0。
def test_missing_credentials_raise_before_any_request() -> None:
    transport = ScriptedTransport([_ok()])
    with pytest.raises(ConfigurationError, match="LLM_API_KEY"):
        OpenAICompatibleProvider(env={}, transport=transport)
    assert transport.calls == []


# 成功请求会把 tools 放进请求体，用量用供应商数字，estimated 为 false。
# 密钥只出现在 Authorization 头里，不进请求正文，也不进 last_meta。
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


# 响应里没有 usage 时，退回字符估算，estimated 为 true。
def test_missing_usage_stays_an_estimate() -> None:
    transport = ScriptedTransport([_ok()])
    provider, _sleeps = _provider(transport)
    provider.complete([{"role": "user", "content": "hi"}])
    assert provider.last_meta is not None
    assert provider.last_meta.usage.estimated is True


# HTTP 401 只请求一次，不睡眠重试；抛出的错误文本里不能出现密钥。
def test_unauthorized_is_not_retried_and_hides_the_key() -> None:
    transport = ScriptedTransport([ScriptedResponse(401, {"error": SECRET})])
    provider, sleeps = _provider(transport)
    with pytest.raises(ProviderError, match="provider HTTP 401") as caught:
        provider.complete([{"role": "user", "content": "hi"}])
    assert SECRET not in str(caught.value)
    assert len(transport.calls) == 1
    assert sleeps == []
    assert provider.last_meta is None


# 先收到 503，睡 0.25 秒再成功。成功那次仍记下供应商用量，尝试次数是 2。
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


# 响应头要求等 30 秒，实际睡眠被封顶成 8 秒，避免一次重试等太久。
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


# 第一次超时后会再试，第二次成功时 attempts 记为 2。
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


# 连续超时把重试次数用完后，抛出原来的超时，不会假装成功，也不留下 last_meta。
def test_timeout_is_exhausted_without_a_fake_success() -> None:
    transport = ScriptedTransport([ExecutionTimeout("provider timed out")] * 3)
    provider, _sleeps = _provider(transport, max_retries=2)
    with pytest.raises(ExecutionTimeout, match="provider timed out"):
        provider.complete([{"role": "user", "content": "hi"}])
    assert len(transport.calls) == 3
    assert provider.last_meta is None


# 消息缺少 role 字段时，在发请求前就失败，假传输的 calls 保持空列表。
def test_malformed_messages_do_not_call_transport() -> None:
    transport = ScriptedTransport([_ok()])
    provider, _sleeps = _provider(transport)
    with pytest.raises(ConfigurationError):
        provider.complete([{"content": "hi"}])
    assert transport.calls == []
