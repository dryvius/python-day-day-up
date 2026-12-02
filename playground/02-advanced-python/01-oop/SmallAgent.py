# 最小可用 Agent 骨架（可替换 LLM 的小 Agent）

from abc import ABC, abstractmethod
from dataclasses import dataclass, field

# ------------------------------------------------------------
# 消息
@dataclass
class Message:
    role: str
    content: str

    def as_dict(self) -> dict:
        return {
            "role": self.role,
            "content": self.content
        }

# ------------------------------------------------------------
# LLM 客户端（ABC 抽象基类）
class LLMClient(ABC):
    # 抽象方法：complate 方法需要子类实现
    @abstractmethod
    def complate(self, prompt: str) -> str:
        """调用 LLM 接口，返回模型响应。"""
        pass

# 实现 EchoLLMClient 客户端（继承 LLMClient 抽象基类）
class EchoLLMClient(LLMClient):
    def complate(self, prompt: str) -> str:
        return f"Echo: {prompt}"

# ------------------------------------------------------------
# Tool 工具（抽象基类）
class BaseTool(ABC):
    def __init__(self, name: str) -> None:
        self.name = name
    
    @abstractmethod
    def run(self, **kwargs) -> object:
        """执行工具并返回结果。"""
        pass

# 实现 SearchTool 工具（继承 BaseTool 抽象基类）
class SearchTool(BaseTool):
    def run(self, query: str, top_k: int = 2) -> list[str]:
        return [f"doc:{query}:{i}" for i in range(top_k)]

# ------------------------------------------------------------
# Agent 类
@dataclass
class Agent:
    llm: LLMClient
    # field 是 dataclass 的装饰器，用于定义类属性
    # default_factory 是 field 的参数，用于定义默认值，这里默认值是 list，即 tools 是一个列表，列表中存储的是 BaseTool 的实例
    tools: list[BaseTool] = field(default_factory=list)
    history: list[Message] = field(default_factory=list)

    # property 是 Python 的装饰器，用于定义属性（用来访问类属性，比如访问 tool_names 方法，就可以把 tool_names 当作一个属性来访问，不需要加括号）
    @property
    def tool_names(self) -> list[str]:
        return [t.name for t in self.tools]

    def ask(self, content: str) -> str:
        # 将用户输入的消息添加到历史记录中
        self.history.append(
            Message(role="user", content=content)
        )
        # 假装先检索再回答
        # t for t in self.tools if t.name == "search" 是 Python 的生成器表达式，用于生成一个生成器，生成器中存储的是工具列表中名字为 search 的工具
        # next(iterator)：从迭代器取下一个元素。这里就是「取第一个名字叫 search 的工具」
        search = next(t for t in self.tools if t.name == "search")
        docs = search.run(query=content)
        prompt = f"q={content}; docs={docs}"
        answer = self.llm.complate(prompt)
        self.history.append(
            Message("assistant", answer)
        )
        return answer

# ------------------------------------------------------------
# 测试
agent = Agent(llm=EchoLLMClient(), tools=[SearchTool("search")])
print(agent.tool_names)
print(agent.ask("what is RAG"))
print(agent.history)