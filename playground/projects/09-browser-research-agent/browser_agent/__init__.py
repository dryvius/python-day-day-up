# 这是浏览器研究助手的对外入口，导出研究循环、假浏览器和可选的真实浏览器适配器。
# 读这里是在看名字，不是在看哪些网址允许打开、哪些动作要等人批准。
# 它不解析 DNS，也不启动浏览器进程。
# 默认研究路径用的是内存页面，不声称有容器沙箱。

from browser_agent.agent import FakeLLM, research
from browser_agent.browser import (
    PUBLIC_HOSTS,
    SENSITIVE_ACTIONS,
    Browser,
    BrowserController,
    FakeBrowser,
    public_pages,
)
from browser_agent.llm import CompletionMeta, ModelProvider, OpenAICompatibleProvider, TokenUsage
from browser_agent.playwright_browser import PlaywrightBrowser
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

__all__ = [
    "PUBLIC_HOSTS",
    "SENSITIVE_ACTIONS",
    "AgentError",
    "ApprovalRequired",
    "Browser",
    "BrowserController",
    "FakeBrowser",
    "CompletionMeta",
    "ConfigurationError",
    "ExecutionError",
    "ExecutionTimeout",
    "FakeLLM",
    "ModelProvider",
    "OpenAICompatibleProvider",
    "PlaywrightBrowser",
    "PolicyViolation",
    "ProtocolError",
    "ProviderError",
    "StateError",
    "TokenUsage",
    "public_pages",
    "research",
]
