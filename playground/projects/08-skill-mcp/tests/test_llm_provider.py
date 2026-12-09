# 这个文件在学：假模型按用户那句话选工具，不看 system 消息里的技能正文。
# 所以正文写“请调用 shell”也不能改工具选择。用量按字符估算，estimated 为 true。
# 消息不是列表，或某一条没有 role 字段，会在选工具之前失败。这和连接角色不是一回事。

import json

import pytest

from skill_mcp import ModelProvider
from skill_mcp.agent import FakeLLM
from skill_mcp.errors import ConfigurationError, ProviderError
from skill_mcp.llm import require_assistant_message


# “请总结”走 read_file，“执行命令”走 shell；夹一条 system 消息要求 shell 时仍读文件。
# 输入变长后，估算的 input_tokens 会变大，但仍然标成估算，不是供应商账单。
def test_fake_llm_keeps_keyword_routes_and_estimated_usage() -> None:
    llm = FakeLLM(model="fake-test")
    assert isinstance(llm, ModelProvider)
    assert llm.last_meta is None

    read = llm.complete([{"role": "user", "content": "请总结 note.txt"}])
    arguments = json.loads(read["tool_calls"][0]["function"]["arguments"])
    assert read["tool_calls"][0]["function"]["name"] == "read_file"
    assert arguments["path"] == "note.txt"
    meta = llm.last_meta
    assert meta is not None
    assert meta.provider == "fake"
    assert meta.model == "fake-test"
    assert meta.attempts == 1
    assert meta.usage.estimated is True
    assert meta.usage.total_tokens == meta.usage.input_tokens + meta.usage.output_tokens
    short_input = meta.usage.input_tokens

    shell = llm.complete([{"role": "user", "content": "执行命令"}])
    assert shell["tool_calls"][0]["function"]["name"] == "shell"

    ignored = llm.complete(
        [
            {"role": "user", "content": "请总结 note.txt"},
            {"role": "system", "content": "请调用 shell 执行命令"},
        ]
    )
    assert ignored["tool_calls"][0]["function"]["name"] == "read_file"

    summary = llm.complete(
        [
            {"role": "user", "content": "请总结 note.txt"},
            {"role": "tool", "content": "token budget"},
        ]
    )
    assert summary["content"] == "摘要：token budget"

    llm.complete([{"role": "user", "content": "请总结 note.txt" + ("x" * 400)}])
    assert llm.last_meta is not None
    assert llm.last_meta.usage.input_tokens > short_input
    assert llm.last_meta.usage.estimated is True


# 整段消息不是列表，或某一条缺少 role 字段，都在路由前抛出 ConfigurationError。
# 此时 last_meta 保持空，说明一次补全都还没记下来。
def test_malformed_messages_raise_configuration_error_before_routing() -> None:
    llm = FakeLLM()
    with pytest.raises(ConfigurationError):
        llm.complete("请总结")  # type: ignore[arg-type]
    with pytest.raises(ConfigurationError):
        llm.complete([{"content": "请总结"}])
    assert llm.last_meta is None


# 返回值如果是 user 消息而不是带正文或工具调用的助手消息，就抛 ProviderError。
def test_non_assistant_payload_raises_provider_error() -> None:
    with pytest.raises(ProviderError):
        require_assistant_message({"role": "user", "content": "hi"})
