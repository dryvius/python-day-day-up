# 异常系统
# 异常不是程序崩了就算了，而是给失败起一个可分类、可追踪、可决策的名字

import json



# ------------------------------------------------------
# try/except/else/finally

'''
try：可能失败的代码（业务主路径）
except：匹配到异常（恢复、转译、记录）
else：try 成功且无 return/break/continue 等提前离开时（成功后逻辑，避免误捕）
finally：离开 try 符合语句前几乎总会执行（清理资源，也可以用 with）
'''

def do_work(x: int) -> int:
    if x < 0:
        raise ValueError("x 不能小于 0")
    return x * 2

def demo(x: int) -> None:
    try:
        result = do_work(x)
    except ValueError as e:
        print(f"value error: {e}")
    else:
        print(f"success: {result}")
    finally:
        print("finally")

demo(3)
demo(-1)



# ------------------------------------------------------
# 捕获尽可能要具体
#   1. 不要用 Exception 捕获所有异常
#   2. 一次性捕获多种同类瞬间错误时，用元祖
# 多个 except 的匹配顺序：自上而下，子类要写在父类前面，否则永远走不到子类分支

text = {"name": "John", "age": 30}

try:
    data = json.loads(text)
# 不要用 Exception 捕获所有异常
except json.JSONDecodeError as e:
    print(f"json 编码错误: {e}")
# 一次性捕获多种同类瞬间错误时，用元祖
except (TimeoutError, ConnectionError) as e:
    print(f"网络错误: {e}")
# 宽捕获适合最外层边界兜底
except Exception as e:
    print(f"其他错误: {e}")



# ------------------------------------------------------
# 将成功路径移出 try 避免误捕，放入 else 分支

def parse_name(text: str) -> dict:
    try:
        # 可能失败的代码，如果成功在这个分支执行，一旦失败，就进入 except 分支
        data = json.loads(text)
    except json.JSONDecodeError as e:
        return {
            "ok": False,
            "error": 'invalid json'
        }
    else:
        return {
            "ok": True,
            "name": data['name']
        }
    finally:
        print("finally")

print(parse_name('{"name": "John", "age": 30}'))
print(parse_name('{bad'))



# ------------------------------------------------------
# 自定义异常
# 内置的 ValueError、RuntimeError 等都太宽泛，上层看到他们，无法直接决定重试还是换工具
# 自定义异常的本质是：用类型表达处理策略差异，而不是换一个同义英文名

# 一层基类 + 少量子类

'''
Exception
    - AgentError
        - ToolError
            - ToolNotFoundError
            - ToolExcutioError
        - LLMError
            - LLMRateLimitError
'''
class AgentError(Exception):
    """ Agent 领域错误基类 """

class ToolError(AgentError):
    def __init__(self, tool_name: str, message: str = "") -> None:
        self.tool_name = tool_name
        super().__init__(message or tool_name)

class ToolNotFoundError(ToolError):
    pass

class ToolExcutioError(ToolError):
    def __init__(self, tool_name: str, message: str, *, retryable: bool = False) -> None:
        self.retryable = retryable
        super().__init__(tool_name, message)

class LLMError(AgentError):
    pass

class LLMRateLimitError(LLMError):
    def __init__(self, retry_after: float) -> None:
        self.retry_after = retry_after
        super().__init__(f"LLM rate limit exceeded, retry after {retry_after} seconds")



# ------------------------------------------------------
# raise 主要负责主动抛出异常
# python 执行到 raise 时，当前函数不会继续执行后面的正常代码，python 开始寻找能够处理这个异常的 except，如果找到，就进入对应的异常处理逻辑，如果没有找到，异常会继续向上层传播，最终可能导致程序终止

'''
raise 使用思维模型：
- 参数不符合、参数类型不正确，推荐 raise ValueError / TypeError
- 当前函数无法正确处理异常，推荐 raise
- 底层异常需要转换为业务异常，推荐 raise ... from e
- 需要统一业务异常体系，推荐自定义异常类
- 资源清理，推荐 finally 或上下文管理器

raise 实际应用：
1. 参数校验（对象创建时就保证自身数据符合基本约束）
2. 业务规则校验
3. 自定义异常类型
'''

# 直接抛出异常
def divide(a: int, b: int) -> float:
    if b == 0:
        raise ValueError("除数不能为 0")
    return a / b

try:
    result = divide(10, 0)
except ValueError as e:
    print(f"[raise 主动抛出异常]: {e}")



# 只写 raise，重新抛出异常
# 场景：下层负责读取配置数据，读取失败，但并不知道怎么处理。所以它记录一些信息，然后通过 raise 抛出，上层接收并进行相应处理
def calculate(a: int, b: int) -> float:
    try:
        result = 10 / 0
    except ZeroDivisionError as e:
        print(f"[只写 raise，重新抛出异常]: {e}")
        raise

try:
    calculate(10, 0)
except ZeroDivisionError as e:
    print(f"[只写 raise，上层接收并进行相应处理]: {e}")



# 指定异常对象重新抛出
def get_user(user_id: int):
    try:
        return database.query(user_id)
    except DatabaseError as e:
        # 表示数据库连接失败时 DatabaseError 底层异常，通过 from e 既能给上层提供更有意义的 RuntimeError 业务异常，又能保留原始异常信息
        raise RuntimeError("用户数据查询失败") from e
try:
    get_user(1)
except RuntimeError as e:
    print(f"[指定异常对象重新抛出]: {e}")