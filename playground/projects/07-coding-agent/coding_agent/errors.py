# 这个文件在学：编程助手把失败分成几类，调用方可以按类型决定停、重试，还是请人批准。
# 类名和项目 8、项目 9 对齐，是为了以后同一套处理能复用，不是说三个项目已经合成平台。
# 它不负责判断某次路径越界或命令危险，只提供异常类型。
# 真正抛出这些异常的，是后面的工作区、模型和会话代码。

"""Error categories for the coding agent.

Later stages raise these types. The class names stay aligned with Project 8 and
Project 9 so a future platform can handle them the same way.
"""

from __future__ import annotations


# 所有本项目异常的共同父类。抓住它就能兜住助手自己抛出的失败。
class AgentError(Exception):
    """Base error for this project."""


# 密钥、超时、步数这类本地配置缺失或无效。还没开始执行动作。
class ConfigurationError(AgentError):
    """Local configuration is missing or invalid."""


# 模型服务失败，或返回的内容不是助手循环能用的消息。
class ProviderError(AgentError):
    """The model provider failed or returned an unusable response."""


# 安全策略在动作发生前就拒绝了它，例如越界路径或不允许的命令。
class PolicyViolation(AgentError):
    """A safety policy rejected the action before it ran."""


# 动作本身被设计成必须先等人点头。没有批准记录就不能往下跑。
class ApprovalRequired(AgentError):
    """A person must approve the action before it can run."""


# 动作已经通过检查，但执行过程中失败了。这和“事先拒绝”不是同一类。
class ExecutionError(AgentError):
    """The action was allowed and then failed."""


# 动作超过时间上限。它同时是超时错误，方便和普通执行失败区分。
class ExecutionTimeout(AgentError, TimeoutError):
    """The action exceeded its time limit."""


# 会话或检查点丢了、过期或损坏。恢复时不能假装记忆还在。
class StateError(AgentError):
    """Session or checkpoint state is missing, stale, or corrupt."""


# 协议消息格式不对或不被支持。编程助手主循环很少走这里，类型是为对齐预留的。
class ProtocolError(AgentError):
    """A protocol message is malformed or unsupported."""
