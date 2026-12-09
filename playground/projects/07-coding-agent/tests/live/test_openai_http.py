# 这个文件是可选的 live 测试。默认 pytest 排除 live 标记，所以平时不会收集它，也不会碰网络。
# 第一则用 httpx 的 MockTransport，请求停在内存里，不会打开套接字。
# 第二则只有同时设置 LLM_LIVE_TESTS=1、密钥、地址和模型才发真请求。
# 缺密钥或不显式打开时会跳过，不发请求。响应里带了 usage 时，用量不能标成估算。
"""httpx adapter and opt-in real calls. httpx is imported inside each test."""

from __future__ import annotations

import os

import pytest

pytestmark = pytest.mark.live


# 防止接上 httpx 适配器后必须联网才能测工具调用。假传输应返回工具调用和厂商用量。
def test_httpx_mock_transport_returns_tool_calls_without_a_socket() -> None:
    httpx = pytest.importorskip("httpx")
    from coding_agent.llm import HttpxTransport, OpenAICompatibleProvider

    seen: list[object] = []

    def handler(request: object) -> object:
        seen.append(request)
        return httpx.Response(
            200,
            json={
                "choices": [
                    {
                        "message": {
                            "role": "assistant",
                            "content": None,
                            "tool_calls": [
                                {
                                    "id": "call_read",
                                    "type": "function",
                                    "function": {"name": "read_file", "arguments": "{}"},
                                }
                            ],
                        }
                    }
                ],
                "usage": {"prompt_tokens": 3, "completion_tokens": 4, "total_tokens": 7},
            },
        )

    client = httpx.Client(transport=httpx.MockTransport(handler))
    try:
        provider = OpenAICompatibleProvider(
            api_key="sk-test-secret-value",
            base_url="https://example.invalid/v1",
            model="gpt-test",
            transport=HttpxTransport(client),
            max_retries=0,
        )
        message = provider.complete([{"role": "user", "content": "hi"}])
    finally:
        client.close()
    assert message["tool_calls"][0]["function"]["name"] == "read_file"
    assert provider.last_meta is not None
    assert provider.last_meta.usage.estimated is False
    assert provider.last_meta.usage.total_tokens == 7
    request = seen[0]
    assert str(request.url) == "https://example.invalid/v1/chat/completions"
    assert request.headers["authorization"] == "Bearer sk-test-secret-value"


# 防止没同时打开 live 开关和三项配置时，仍然向真实地址发请求。
# 缺密钥或未显式打开会跳过，不发请求。
def test_real_call_is_skipped_unless_explicitly_enabled() -> None:
    pytest.importorskip("httpx")
    from coding_agent.llm import OpenAICompatibleProvider

    names = ("LLM_API_KEY", "LLM_BASE_URL", "LLM_MODEL")
    enabled = os.environ.get("LLM_LIVE_TESTS") == "1" and all(os.environ.get(name) for name in names)
    if not enabled:
        pytest.skip("set LLM_LIVE_TESTS=1 plus LLM_API_KEY, LLM_BASE_URL, and LLM_MODEL")
    provider = OpenAICompatibleProvider(max_retries=1, timeout_seconds=20)
    message = provider.complete([{"role": "user", "content": "Reply with the single word pong."}])
    assert message["role"] == "assistant"
    assert provider.last_meta is not None
