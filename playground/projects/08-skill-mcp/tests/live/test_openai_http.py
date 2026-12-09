# 这个文件在学：可选的 httpx 适配器。httpx 的 import 写在每个测试函数里面。
# 默认用 MockTransport 假装服务器，不打开真实网络。
# 只有同时设置 LLM_LIVE_TESTS=1 以及密钥、地址、模型时，才会打一次真的模型接口。
# 它检查的是聊天补全，不是官方 MCP SDK。

"""httpx adapter and opt-in real calls. httpx is imported inside each test."""

from __future__ import annotations

import os

import pytest

pytestmark = pytest.mark.live


# 用 httpx 的假传输返回一次工具调用，确认适配器能解析供应商用量，且密钥进了请求头。
# 整个过程不建立真实网络连接。
def test_httpx_mock_transport_returns_tool_calls_without_a_socket() -> None:
    httpx = pytest.importorskip("httpx")
    from skill_mcp.llm import HttpxTransport, OpenAICompatibleProvider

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


# 没打开 LLM_LIVE_TESTS，或缺少密钥、地址、模型这三项时，这条用例直接跳过。
def test_real_call_is_skipped_unless_explicitly_enabled() -> None:
    pytest.importorskip("httpx")
    from skill_mcp.llm import OpenAICompatibleProvider

    names = ("LLM_API_KEY", "LLM_BASE_URL", "LLM_MODEL")
    enabled = os.environ.get("LLM_LIVE_TESTS") == "1" and all(os.environ.get(name) for name in names)
    if not enabled:
        pytest.skip("set LLM_LIVE_TESTS=1 plus LLM_API_KEY, LLM_BASE_URL, and LLM_MODEL")
    provider = OpenAICompatibleProvider(max_retries=1, timeout_seconds=20)
    message = provider.complete([{"role": "user", "content": "Reply with the single word pong."}])
    assert message["role"] == "assistant"
    assert provider.last_meta is not None
