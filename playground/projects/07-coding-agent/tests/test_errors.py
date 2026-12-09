# 这个文件只检查异常类的继承关系，证明各类失败都能被 AgentError 一起接住。
# 执行超时同时还是内置的 TimeoutError，调用方按超时捕获时也不会漏掉。
# 默认不访问网络：这里没有模型、传输层、文件或子进程。
from __future__ import annotations

from coding_agent.errors import (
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


# 防止某一类失败脱离 AgentError，导致上层 except AgentError 漏掉配置、策略或状态错误。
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


# 防止执行超时不再继承 TimeoutError，调用方用内置超时分支时会漏接。
def test_execution_timeout_is_also_a_builtin_timeout() -> None:
    assert issubclass(ExecutionTimeout, TimeoutError)
