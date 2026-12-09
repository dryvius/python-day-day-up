# 这个文件在学：可选的 httpx 传输。默认 pytest 排除 live，所以不会联网。
# httpx 的导入必须留在每个测试函数体内，不能为了阅读把它提到文件顶部。
# 没安装 httpx 时，函数开头会跳过。第一段用假传输，不打开真实套接字。
# 第二段只有 LLM_LIVE_TESTS=1 且密钥、地址、模型名都有时，才请求真模型。
"""httpx adapter and opt-in real calls. httpx is imported inside each test."""

from __future__ import annotations

import os

import pytest

pytestmark = pytest.mark.live


# 用 httpx 的 MockTransport 收回工具调用和供应商用量。地址是 example.invalid，不连网。
def test_httpx_mock_transport_returns_tool_calls_without_a_socket() -> None:
    httpx = pytest.importorskip("httpx")
    from browser_agent.llm import HttpxTransport, OpenAICompatibleProvider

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


# 开关或三个环境变量缺任何一个，就跳过。跳过时不会创建客户端，也不会发请求。
def test_real_call_is_skipped_unless_explicitly_enabled() -> None:
    pytest.importorskip("httpx")
    from browser_agent.llm import OpenAICompatibleProvider

    names = ("LLM_API_KEY", "LLM_BASE_URL", "LLM_MODEL")
    enabled = os.environ.get("LLM_LIVE_TESTS") == "1" and all(os.environ.get(name) for name in names)
    if not enabled:
        pytest.skip("set LLM_LIVE_TESTS=1 plus LLM_API_KEY, LLM_BASE_URL, and LLM_MODEL")
    provider = OpenAICompatibleProvider(max_retries=1, timeout_seconds=20)
    message = provider.complete([{"role": "user", "content": "Reply with the single word pong."}])
    assert message["role"] == "assistant"
    assert provider.last_meta is not None
