# 这个文件在学：研究助手把失败分成几类，方便调用方按类处理。
# 配置、模型、策略、批准、执行、状态、协议这些错误共用一个基类 AgentError。
# 执行超时同时还是 Python 自带的 TimeoutError，原来抓超时的写法仍然有效。
# 这里只检查继承关系，不打开浏览器，也不调用模型。

from __future__ import annotations

from browser_agent.errors import (
    AgentError,
    ApprovalRequired,
    ConfigurationError,
    ExecutionError,
    ExecutionTimeout,
    PolicyViolation,
    ProtocolError,
    ProviderError,
    StateError,
)


# 每一类项目错误都应当是 AgentError 的子类，这样 except AgentError 能一次兜住。
def test_error_categories_share_one_base() -> None:
    categories = (
        ConfigurationError,
        ProviderError,
        PolicyViolation,
        ApprovalRequired,
        ExecutionError,
        ExecutionTimeout,
        StateError,
        ProtocolError,
    )
    for category in categories:
        assert issubclass(category, AgentError)


# ExecutionTimeout 也是内置 TimeoutError，两种 except 都能接住它。
def test_execution_timeout_is_also_a_builtin_timeout() -> None:
    assert issubclass(ExecutionTimeout, TimeoutError)
