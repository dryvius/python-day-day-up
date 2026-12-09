# 这是技能与 MCP 教学项目的对外入口，导出技能、工具注册表和进程内的消息桥。
# 读这里是在看可以 import 哪些名字，不是在看权限怎么判。
# 它不解析 SKILL.md，也不监听标准输入；那些在 runtime 和 stdio。
# 这里的消息形状只供本课程使用，不声称兼容官方 MCP SDK。

from skill_mcp.llm import CompletionMeta, ModelProvider, OpenAICompatibleProvider, TokenUsage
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
from skill_mcp.runtime import (
    McpClient,
    McpServer,
    Skill,
    SkillRegistry,
    ToolRegistry,
    ToolSpec,
    load_skill,
    parse_skill,
    select_skill,
    smoke_skill,
)

__all__ = [
    "AgentError",
    "ApprovalRequired",
    "CompletionMeta",
    "ConfigurationError",
    "ExecutionError",
    "ExecutionTimeout",
    "McpClient",
    "McpServer",
    "ModelProvider",
    "OpenAICompatibleProvider",
    "PolicyViolation",
    "ProtocolError",
    "ProviderError",
    "Skill",
    "SkillRegistry",
    "StateError",
    "TokenUsage",
    "ToolRegistry",
    "ToolSpec",
    "load_skill",
    "parse_skill",
    "select_skill",
    "smoke_skill",
]
