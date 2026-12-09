# 这个文件证明 FakeLLM 按用户原话选择工具，并给出一份估算用量。
# Fake 用量是估算：大约四个字符折成一个 token，estimated 必须为 True，不能当成厂商账单。
# 输入变长时，估算的输入 token 会变大，但仍然是估算。
# 默认不访问网络，因为假模型没有传输层，坏消息在路由前就以配置错误停下。
import json

import pytest

from coding_agent import FakeLLM, ModelProvider
from coding_agent.errors import ConfigurationError, ProviderError
from coding_agent.llm import require_assistant_message


# 防止关键词路由被改乱：读文件、删库、工具结果后收尾，必须仍走到对应动作。
# 用量必须标成估算；输入变长时估算的输入 token 要跟着变。
def test_fake_llm_keeps_keyword_routes_and_estimated_usage() -> None:
    llm = FakeLLM(model="fake-test")
    assert isinstance(llm, ModelProvider)
    assert llm.last_meta is None

    read = llm.complete([{"role": "user", "content": "读取 README"}])
    assert read["tool_calls"][0]["function"]["name"] == "read_file"
    meta = llm.last_meta
    assert meta is not None
    assert meta.provider == "fake"
    assert meta.model == "fake-test"
    assert meta.attempts == 1
    assert meta.latency_ms >= 0
    assert meta.usage.estimated is True
    assert meta.usage.total_tokens == meta.usage.input_tokens + meta.usage.output_tokens
    short_input = meta.usage.input_tokens

    deleted = llm.complete([{"role": "user", "content": "请删除仓库"}])
    arguments = json.loads(deleted["tool_calls"][0]["function"]["arguments"])
    assert arguments["command"] == "rm -rf ."

    done = llm.complete(
        [
            {"role": "user", "content": "读取 README"},
            {"role": "tool", "content": "project readme"},
        ]
    )
    assert done["content"] == "已根据工具结果完成。"

    longer = llm.complete([{"role": "user", "content": "读取 README" + ("x" * 400)}])
    assert longer["tool_calls"][0]["function"]["name"] == "read_file"
    assert llm.last_meta is not None
    assert llm.last_meta.usage.input_tokens > short_input
    assert llm.last_meta.usage.estimated is True


# 防止坏消息先进入路由再失败。格式不对应立刻是配置错误，并且不能留下用量记录。
def test_malformed_messages_raise_configuration_error_before_routing() -> None:
    llm = FakeLLM()
    with pytest.raises(ConfigurationError):
        llm.complete("读取 README")  # type: ignore[arg-type]
    with pytest.raises(ConfigurationError):
        llm.complete([{"content": "读取 README"}])
    assert llm.last_meta is None


# 防止模型返回的不是 assistant 消息时，被当成正常回复继续往下执行。
def test_non_assistant_payload_raises_provider_error() -> None:
    with pytest.raises(ProviderError):
        require_assistant_message({"role": "user", "content": "hi"})
