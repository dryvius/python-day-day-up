# 这个文件在学：技能项目把失败分成几类，调用方能区分配置错、策略拒绝和执行失败。
# 类名与编程助手、浏览器研究助手对齐，方便以后共用处理方式，不是三个项目已经合并。
# 它不判断技能正文能不能扩权，也不读取 stdio 里的角色。
# 真正抛出这些异常的是运行时和模型客户端。

"""Error categories for the skill and MCP project.

Later stages raise these types. The class names stay aligned with Project 7 and
Project 9 so a future platform can handle them the same way.
"""

from __future__ import annotations


# 技能项目所有异常的共同父类。
class AgentError(Exception):
    """Base error for this project."""


# 本地配置缺失或无效，例如模型密钥没给全。此时还不会发请求。
class ConfigurationError(AgentError):
    """Local configuration is missing or invalid."""


# 模型服务失败，或返回的内容不是技能循环能用的助手消息。
class ProviderError(AgentError):
    """The model provider failed or returned an unusable response."""


# 安全策略在动作发生前拒绝了它。技能不允许的工具走的是调用结果，不一定抛这个类。
class PolicyViolation(AgentError):
    """A safety policy rejected the action before it ran."""


# 动作被设计成必须等人批准。本项目的演示路径更多用角色拒绝，而不是这条异常。
class ApprovalRequired(AgentError):
    """A person must approve the action before it can run."""


# 动作已通过检查，但执行过程中失败了。
class ExecutionError(AgentError):
    """The action was allowed and then failed."""


# 动作超过时间上限，同时算作超时错误。
class ExecutionTimeout(AgentError, TimeoutError):
    """The action exceeded its time limit."""


# 技能依赖、角色绑定或会话状态不成立。例如角色已经绑定却想改成另一个。
class StateError(AgentError):
    """Session or checkpoint state is missing, stale, or corrupt."""


# 协议消息损坏或不被支持。简易 stdio 桥遇到坏 JSON 时用错误对象，不一定抛这个类。
class ProtocolError(AgentError):
    """A protocol message is malformed or unsupported."""
