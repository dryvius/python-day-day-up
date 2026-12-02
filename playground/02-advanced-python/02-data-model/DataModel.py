# 常用 dunder 方法
from dataclasses import dataclass

# ----------------------------------------------------
# __repr__ 与 __str__ 展示与调试
# repr=False 表示不自动生成 __repr__ 方法
@dataclass(repr=False)
class Person:
    name: str
    age: int

    # __str__ 面向可读展示
    def __str__(self, ) -> str:
        return f"Person: My name is {self.name}, and I am {self.age} years old."

    # __repr__ 面向开发调试
    # !r 表示使用原始字符串（raw string），即不进行转义
    # dataclass 会自动生成 __repr__ 方法，需要时可覆盖
    # def __repr__(self) -> str:
    #     return f"Person(name={self.name!r}, age={self.age!r})"

dryvius = Person("dryvius", 18)
print("[__repr__ 与 __str__]: ", dryvius)
print("[__repr__ 与 __str__]: ", repr(dryvius))



# ----------------------------------------------------
# __bool__ 与 __len__ 真假值与长度
# 优先级：__bool__ > __len__ > 两者都没有，对象恒为 True
class Buffer:
    def __init__(self, items: list | None = None) -> None:
        self.items = items if items is not None else []

    def __len__(self) -> int:
        return len(self.items)
    
    def __bool__(self) -> bool:
        return len(self.items) > 0

buf = Buffer()
print("[__bool__ 与 __len__]: ", len(buf))
print("[__bool__ 与 __len__]: ", bool(buf))
buf.items.append(1)
print("[__bool__ 与 __len__]: ", len(buf))
print("[__bool__ 与 __len__]: ", bool(buf))



# ----------------------------------------------------
# __eq__ 相等比较
# 默认 == 对自定义实例往往是比较是不是同一个对象，而不是比业务内容是否相同。但是业务中经常需要比较业务内容是否相同

# 方法一，通过 @dataclass 装饰器自动生成 __eq__ 方法，字段相等即相等
@dataclass
class ToolCall1:
    name: str
    age: int

print("[__eq__ 相等比较]: ", ToolCall1("dryvius", 18) == ToolCall1("dryvius", 18))

# 方法二，手写 class
class ToolCall2:
    def __init__(self, name: str, age: int) -> None:
        self.name = name
        self.age = age

    def __eq__(self, other: object) -> bool:
        if not isinstance(other, ToolCall2):
            # 返回 NotImplemented 表示不支持与 other 比较，而不是武断返回 False
            return NotImplemented
        return self.name == other.name and self.age == other.age

print("[__eq__ 相等比较]: ", ToolCall2("dryvius", 18) == ToolCall2("dryvius", 18))



# ----------------------------------------------------
# __len__ / __contains__ / __getitem__ / ... 容器协议
# 容器协议是 Python 中的一种约定，用于定义容器对象的接口。容器对象是能够容纳其他对象的对象，例如列表、字典、集合等。

from typing import Iterator

@dataclass
class Message:
    role: str
    content: str

    def __str__(self) -> str:
        return f"[role={self.role}, content={self.content}]"

class MessageList:
    def __init__(self) -> None:
        self._items: list[Message] = []

    def add(self, message: Message) -> None:
        self._items.append(message)

    def __len__(self) -> int:
        return len(self._items)

    def __bool__(self) -> bool:
        return len(self._items) > 0

    # 用于支持 in 操作符，判断消息是否在列表中
    def __contains__(self, role: str) -> bool:
        ''' 当前用于判断消息列表中是否包含指定角色的消息 '''
        return any(item.role == role for item in self._items)
    
    def __iter__(self) -> Iterator[Message]:
        return iter(self._items)

    def __repr__(self) -> str:
        return f"MessageList(items={self._items!r})"
    
    def __getitem__(self, index: int) -> Message:
        return self._items[index]

    def __setitem__(self, index: int, message: Message) -> None:
        self._items[index] = message

    def __delitem__(self, index: int) -> None:
        del self._items[index]

messages = MessageList()
print(bool(messages))
messages.add(Message(role="user", content="Hello, how are you?"))
messages.add(Message(role="assistant", content="I am fine, thank you!"))
print(len(messages))
print("user" in messages)
print("system" in messages)
print(messages[0])
print(messages[-1])
for msg in messages:
    print(str(msg))



# ----------------------------------------------------
# 可可调用对象 __call__
# 可调用对象是能够像函数一样被调用的对象，例如函数、方法、类等。
@dataclass
class Greeter:
    def __init__(self, pre: str) -> None:
        self.pre = pre

    def __call__(self, name: str) -> str:
        return f"{self.pre} {name}"

hello = Greeter("Hello")
print(hello("world"))


    