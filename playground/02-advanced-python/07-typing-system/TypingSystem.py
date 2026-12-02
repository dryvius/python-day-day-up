# 类型系统
# 运行时通常不会检查类型注解，而是通过工具在开发期进行静态检查
# 静态检查 ≠ 运行时校验



# ------------------------------------------------------
# 函数注解
# role: role -> 参数注解
# dict[str, str] -> 返回值注解

def get_message(role: str, content: str) -> dict[str, str]:
    return {
        "role": role,
        "content": content
    }

msg = get_message("user", "Hello, world!")
print(f"[函数注解]: {msg}")



# ------------------------------------------------------
# 容器元素类型

# list[元素类型]
names: list[str] = ["John", "Jane", "Jim"]
# dict[键类型, 值类型]
scores: dict[str, int] = {
    "John": 95
}
# tuple[第一项, 第二项, ...] 定长异构 / 同质不定长
pair: tuple[str, int] = ("John", 95)
# set[元素类型]
unique: set[int] = {1, 2, 3}

# 嵌套
messages: list[dict[str, str]] = [
    {
        "role": "user",
        "content": "Hello, world!"
    },
    {
        "role": "assistant",
        "content": "Hello, world!"
    }
]



# ------------------------------------------------------
# Optional、Union、Literal

from typing import Optional, Union, Literal

# 可空：str | None -> 既可以是字符串，也可以是 None
# 新写法
def normalize(content: str | None) -> str | None:
    # 需要提前收窄
    if content is None:
        return None
    text = content.strip()
    return text

# 等价老写法
def normalize_old(content: Optional[str]) -> Optional[str]:
    if content is None:
        return None
    text = content.strip()
    return text


# 联合类型：Union / |
# 同一个位置可能接受多种合法形态：ID 既可能是 int 也可能是 str；工具结果可能是文本或结构化 dict
# 新写法
Id = int | str
# 等价老写法
Id_old = Union[int, str]
def as_str_id(value: Id) -> str:
    return str(value)

# 切合 Agent 工具输出
ToolOutput = str | dict[str, object] | list[str]

# 使用前分支收窄
def summarize(output: str | list[str]) -> str:
    if isinstance(output, list):
        return ", ".join(output)
    return output


# Literal 限定有限取值（有点类似于 ts 中的枚举），它区分大小写
# 运行时不会自动拒绝非法字符串，要拦截得自己 raise 或用 pydantic
Role = Literal["system", "user", "assistant"]
def create_message(role: Role, content: str) -> dict[str, str]:
    return {
        "role": role,
        "content": content
    }

# 显式校验啊含糊
def assert_role(role: str) -> Role:
    allowed: tuple[Role, ...] = ("system", "user", "assistant")
    if role not in allowed:
        raise ValueError(f"[显式校验]: 非法角色 - {role}")
    return role



# ------------------------------------------------------
# TypedDict，是 dict 形状的核心，它是专门描述“这就是一个有固定字段的 dict”

'''
NotRequired 在 Python 3.11+ 中被引入，但如果你使用的是 Python 3.10，则需要从 typing_extensions 导入。

TypedDict vs @dataclass
1. TypedDict
    - 本来就是 JSON 或 dict 形态
    - 与外部 API 载荷对齐
    - 轻量化标注现有 dict
    - 序列化几乎零成本
2. @dataclass
    - 需要方法或行为
    - 领域对象更丰富
    - 想要运行时对象
    - 要 asdict / 自己转换
'''

from typing import TypedDict
from typing_extensions import NotRequired  # Python 3.10
# try:
#     from typing import NotRequired  # Python 3.11+
# except ImportError:
#     from typing_extensions import NotRequired  # Python 3.10

class MessageDict(TypedDict):
    role: str
    content: str
    name: NotRequired[str] # 可选没有这个 key
def last_content(messages: list[MessageDict]) -> str | None:
    if not messages:
        return None
    return messages[-1]["content"]

# 更贴近真实 Agent
Colors = Literal["red", "green", "blue"]
class AgentColor(TypedDict):
    name: str
    color: Colors



# ------------------------------------------------------
# 结构化接口 Protocol（类似于 ts 的 interface，看形状，不看血缘）

'''
Protocol vs ABC
1. Protocol
    - 偏向静态检查
    - 不必继承，有匹配方法即可
    - 适合解耦、插件、鸭子类型
    - 方法体写 ... 占位即可
2. ABC
    - 运行时也可拦（不能实例化抽象类）
    - 需要显式继承
    - 适合强制实现、共享默认逻辑
    - @abstractmethod 装饰器
'''

from typing import Protocol, runtime_checkable

# 定义形状
class LLMClient(Protocol):
    def complate(self, prompt: str) -> str:
        ...

class EchoLLM:
    def complate(self, prompt: str) -> str:
        return f"Echo: {prompt}"

class UpperLLM:
    def complate(self, prompt: str) -> str:
        return prompt.upper()

def ask(llm: LLMClient, prompt: str) -> str:
    return llm.complate(prompt)

print(ask(EchoLLM(), "hello"))
print(ask(UpperLLM(), "hello"))

# 需要运行时检查，使用 @runtime_checkable 装饰器（它只检查属性或方法是否存在，不深度检查签名，别把它当成 mypy）
@runtime_checkable
class SupportsCompletion(Protocol):
    def complete(self, prompt: str) -> str:
        ...
print(isinstance(EchoLLM(), SupportsCompletion))



# ------------------------------------------------------
# 泛型 Generic 基础
# 泛型的本质是让类型能够像变量一样被参数化，从而编写一份代码，适配多种数据类型，同时保留严格的类型约束
# 容器结构相同，装的东西不同，写成 data: Any 等于放弃检查，为每种类型复制一个类，又太麻烦

from typing import Generic, TypeVar

# TypeVar 是泛型变量的声明，它是一个类型变量，可以被用来表示一个类型
T = TypeVar("T")


# 基础使用（使用在函数的泛型参数）
def get_data(data: T) -> T:
    return data


# 泛型类（使用在类的泛型参数）
class MyContainer(Generic[T]):
    def __init__(self, data: T):
        self.data = data
    
    def get_value(self) -> T:
        return self.data

str_container = MyContainer[str]("hello")
print(str_container.get_value())
int_container = MyContainer[int](123)
print(int_container.get_value())


# 多参数类型
K = TypeVar("K")
V = TypeVar("V")

class MyContainerDict(Generic[K, V]):
    def __init__(self, key: K, value: V):
        self.key = key
        self.value = value

dict_container = MyContainerDict[str, int]("hello", 123)
print(dict_container.key)


# 泛型约束
# bound 约束泛型变量必须是 float 或其子类才行
M = TypeVar("M", bound=float)
# 表示 N 只能是 int 或 float 类型之一
N = TypeVar("N", int, float)



# ------------------------------------------------------
# 实际示例：后端 API 返回统一格式

'''
response data:
    {
        "code": 200,
        "message": "success",
        "data": {
            ... // 不同业务返回的数据结构不同
        }
    }
'''

from dataclasses import dataclass

TYPE = TypeVar("TYPE")

class APIResponse(Generic[TYPE]):
    def __init__(self, code: int, message: str, data: TYPE):
        self.code = code
        self.message = message
        self.data = data

# 定义业务模型
@dataclass
class User:
    id: int
    name: str

@dataclass
class Product:
    id: int
    name: str
    price: float

# 定义 API 响应
user_response = APIResponse[User](200, "success", User(1, "John"))
product_response = APIResponse[Product](200, "success", Product(1, "Product 1", 100.0))



# ------------------------------------------------------
# Pyright / mypy 类型检查工具
# 注解本身不会喊疼，没有检查器，只是写了高级注解。有了 pyright / mypy，契约才真正开始工作

