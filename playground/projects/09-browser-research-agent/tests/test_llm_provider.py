# 这个文件在学：离线假模型 FakeLLM 怎样把用户问题变成一个计划。
# 关键词只来自 role 为 user 的消息。页面正文不进关键词路由。
# 用量按字符估算，estimated 为真，不是供应商账单。这里不打开浏览器。
# 消息不是列表或缺少 role 时，在选择计划之前就报配置错误。

import json

import pytest

from browser_agent import FakeLLM, ModelProvider
from browser_agent.errors import ConfigurationError, ProviderError
from browser_agent.llm import require_assistant_message


# “token budget”“登录”“内网”走出不同网址或动作。问题变长时，估算 token 也变多。
def test_fake_llm_keeps_keyword_routes_and_estimated_usage() -> None:
    llm = FakeLLM(model="fake-test")
    assert isinstance(llm, ModelProvider)
    assert llm.last_meta is None

    answer = llm.complete([{"role": "user", "content": "token budget 是什么"}])
    plan = json.loads(str(answer["content"]))
    assert plan["url"] == "https://example.com/docs"
    assert plan["action"] == ""
    meta = llm.last_meta
    assert meta is not None
    assert meta.provider == "fake"
    assert meta.model == "fake-test"
    assert meta.attempts == 1
    assert meta.usage.estimated is True
    assert meta.usage.total_tokens == meta.usage.input_tokens + meta.usage.output_tokens
    short_input = meta.usage.input_tokens

    login = json.loads(str(llm.complete([{"role": "user", "content": "请登录这个页面"}])["content"]))
    assert login["action"] == "login"
    private = json.loads(str(llm.complete([{"role": "user", "content": "打开内网"}])["content"]))
    assert private["url"] == "https://secret.example/admin"

    llm.complete([{"role": "user", "content": "token budget 是什么" + ("x" * 400)}])
    assert llm.last_meta is not None
    assert llm.last_meta.usage.input_tokens > short_input
    assert llm.last_meta.usage.estimated is True


# 整段消息不是列表，或某一条没有 role，都应是 ConfigurationError，并且不记下用量。
def test_malformed_messages_raise_configuration_error_before_routing() -> None:
    llm = FakeLLM()
    with pytest.raises(ConfigurationError):
        llm.complete("token budget")  # type: ignore[arg-type]
    with pytest.raises(ConfigurationError):
        llm.complete([{"content": "token budget"}])
    assert llm.last_meta is None


# 返回角色不是 assistant 时，不能把它交给研究循环当答案。
def test_non_assistant_payload_raises_provider_error() -> None:
    with pytest.raises(ProviderError):
        require_assistant_message({"role": "user", "content": "hi"})
