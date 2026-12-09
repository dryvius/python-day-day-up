# 这个文件在学：研究助手把失败分成几类，方便区分配置、策略、批准和执行问题。
# 类名与编程助手、技能项目对齐，是为了以后能共用处理方式，不是三个项目已经合并。
# 它不检查网址允许名单，也不启动浏览器。
# 假浏览器的拒绝大多写成状态字典，不一定抛出这些异常。

"""Error categories for the browser research agent.

Later stages raise these types. The class names stay aligned with Project 7 and
Project 8 so a future platform can handle them the same way.
"""

from __future__ import annotations


# 研究助手所有异常的共同父类。
class AgentError(Exception):
    """Base error for this project."""


# 本地配置缺失或无效。缺少模型密钥时会走这一类，并且不会发请求。
class ConfigurationError(AgentError):
    """Local configuration is missing or invalid."""


# 模型服务失败，或返回的内容不是研究循环能用的助手消息。
class ProviderError(AgentError):
    """The model provider failed or returned an unusable response."""


# 安全策略在动作发生前拒绝了它。不允许的主机在假浏览器里通常是状态，不是这个异常。
class PolicyViolation(AgentError):
    """A safety policy rejected the action before it ran."""


# 动作必须等人批准。敏感点击会先返回需要人工，批准接口本身不抛这个类。
class ApprovalRequired(AgentError):
    """A person must approve the action before it can run."""


# 动作已经允许，但执行过程中失败了。
class ExecutionError(AgentError):
    """The action was allowed and then failed."""


# 动作超过时间上限，同时算作超时错误。
class ExecutionTimeout(AgentError, TimeoutError):
    """The action exceeded its time limit."""


# 批准编号不存在，或会话状态损坏。未知批准不能当成已经同意。
class StateError(AgentError):
    """Session or checkpoint state is missing, stale, or corrupt."""


# 协议消息损坏或不被支持。研究循环目前很少抛它，类型是为对齐预留的。
class ProtocolError(AgentError):
    """A protocol message is malformed or unsupported."""
