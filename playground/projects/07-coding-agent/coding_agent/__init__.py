# 这是编程助手项目的对外入口，把智能体、会话、工作区和工具名字集中导出来。
# 读这个文件是在看“外面可以调用哪些名字”，不是在看它们怎么判断安全。
# 它不负责批准命令、读写文件或调用模型，那些逻辑在同目录的其他模块里。
# 这里也不启动 pytest，更不把测试子进程当成沙箱。

from coding_agent.agent import CodingAgent, FakeLLM, RunResult
from coding_agent.llm import CompletionMeta, ModelProvider, OpenAICompatibleProvider, TokenUsage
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
from coding_agent.session import GoalAction, Session, SessionStatus, SessionStore
from coding_agent.testing import TestResult, run_pytest
from coding_agent.tools import execute_tool, is_dangerous
from coding_agent.workspace import Workspace

__all__ = [
    "AgentError",
    "ApprovalRequired",
    "CodingAgent",
    "CompletionMeta",
    "ConfigurationError",
    "ExecutionError",
    "ExecutionTimeout",
    "FakeLLM",
    "GoalAction",
    "ModelProvider",
    "OpenAICompatibleProvider",
    "PolicyViolation",
    "ProtocolError",
    "ProviderError",
    "RunResult",
    "Session",
    "SessionStatus",
    "SessionStore",
    "StateError",
    "TestResult",
    "TokenUsage",
    "Workspace",
    "execute_tool",
    "is_dangerous",
    "run_pytest",
]
