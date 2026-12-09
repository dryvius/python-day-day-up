# 学习路线：Project 10 · 异常名称与 Project 7～9 相同，避免以后再发明一套类名。
# 这一刀只会抛出 StateError 和 ConfigurationError。其余类型先放在这里，调用方还用不到。
# 名称对齐不是把 coding_agent、skill_mcp、browser_agent 导入本包。

"""Error categories for the personal-agent platform."""

from __future__ import annotations


class AgentError(Exception):
    """Base error for this project."""


class ConfigurationError(AgentError):
    """Local configuration is missing or invalid."""


class ProviderError(AgentError):
    """The model provider failed or returned an unusable response."""


class PolicyViolation(AgentError):
    """A safety policy rejected the action before it ran."""


class ApprovalRequired(AgentError):
    """A person must approve the action before it can run."""


class ExecutionError(AgentError):
    """The action was allowed and then failed."""


class ExecutionTimeout(AgentError, TimeoutError):
    """The action exceeded its time limit."""


class StateError(AgentError):
    """Session state is missing, misplaced, or belongs to someone else."""


class ProtocolError(AgentError):
    """A protocol message is malformed or unsupported."""
