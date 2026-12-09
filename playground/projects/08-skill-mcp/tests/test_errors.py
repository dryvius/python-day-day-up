# 这个文件在学：失败被分成几类，它们都继承同一个 AgentError，调用方可以按类型处理。
# 超时同时是 Python 内置的 TimeoutError，所以捕获超时的代码也能接住它。
# 这里只检查继承关系，不判断技能正文能不能扩权，也不读取连接角色。

from __future__ import annotations

from skill_mcp.errors import (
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


# 配置、模型、策略、批准、执行、超时、状态、协议这八类，都是 AgentError 的子类。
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


# ExecutionTimeout 既是项目自己的执行错误，也是内置 TimeoutError 的子类。
def test_execution_timeout_is_also_a_builtin_timeout() -> None:
    assert issubclass(ExecutionTimeout, TimeoutError)
