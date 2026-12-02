# 装饰器
# 装饰器本质是：闭包、*args/**kwargs、高阶函数
# 不需要改变函数核心逻辑，即可给函数加上“重试、计时、日志、鉴权”等横切能力

import time
from functools import wraps, update_wrapper

# ------------------------------------------------------
# 函数装饰器
# 本质就是函数进，函数出（其实就是一个接受函数、返回函数的高阶函数）
# @ 符号知识语法糖

def logged(fn):
    def wrapper(*args, **kwargs):
        print(f"calling {fn.__name__}")
        return fn(*args, **kwargs)
    return wrapper

def add(a, b):
    return a + b

# @logged 等价于 add = logged(add)
add = logged(add)
print(add(1, 2))



# ------------------------------------------------------
# 生产级最小完整模版

def loggedFactory(fn):
    # 使用 wraps 装饰器，保留被装饰函数的元信息
    @wraps(fn)
    def wrapper(*args, **kwargs):
        # 前处理
        print(f"-> {fn.__name__}")
        result = fn(*args, **kwargs)
        # 后处理
        print(f"<- {fn.__name__}")
        return result
    return wrapper

@loggedFactory
def greet(name: str) -> str:
    """say hi"""
    return f"hi, {name}!"

print(greet("Alice"))
print(greet.__name__)
print(greet.__doc__)



# ------------------------------------------------------
# 带参数的装饰器
# 通过传入不同的参数，改变装饰器的行为
# 核心：
#   1. 第一层接收装饰器参数
#   2. 第二层接收被装饰函数
#   3. 第三层真正执行增强逻辑

# 第一层
def logger(level: str):
    # 第二层
    def decorator(fn):
        # 第三层
        @wraps(fn)
        def wrapper(*args, **kwargs):
            print(f"[{level}] start")
            result = fn(*args, **kwargs)
            print(f"[{level}] end")
            return result
        return wrapper
    return decorator

@logger(level="INFO")
def say_hello():
    print("hello, Python!")
say_hello()




# ------------------------------------------------------
# 重试装饰器

# 设置最大重试次数、重试间隔
def retry(max_retries: int = 3, delay: float = 1.0):
    def decorator(fn):
        @wraps(fn)
        def wrapper(*args, **kwargs):
            for _ in range(1, max_retries + 1):
                try:
                    print(f"第 {_} 次尝试")
                    return fn(*args, **kwargs)
                except Exception as err:
                    print(f"第 {_} 次尝试失败: {err}")
                    # 最后一次失败不再重试
                    if _ == max_retries:
                        raise err
                    # 重试间隔
                    time.sleep(delay)
        return wrapper
    return decorator

@retry(max_retries=3, delay=2.0)
def request_api():
    print("接口正在请求中...")
    raise Exception("接口请求失败")

try:
    request_api()
except Exception as err:
    print(f"[接口请求最终失败]: {err}")



# ------------------------------------------------------
# 权限装饰器

class AuthError(PermissionError):
    pass

def auth(role: str):
    def decorator(fn):
        @wraps(fn)
        def wrapper(*args, **kwargs):
            if role !="admin":
                raise AuthError("没有执行权限")
            return fn(*args, **kwargs)
        return wrapper
    return decorator

@auth(role="editor")
def delete_user():
    print(f"删除用户")

try:
    delete_user()
except Exception as err:
    print(f"[删除用户最终失败]: {err}")



# ------------------------------------------------------
# 类装饰器
# 类装饰器就是使用一个类来实现装饰器功能，通常通过 __init__() 接收被装饰函数，通过 __call__() 实现函数调用时的拦截和增强

class LoggerClass:
    """简单类装饰器：日志装饰器"""

    # 通过 __init__() 接收被装饰函数
    def __init__(self, fn):
        self.fn = fn

    # 通过 __call__() 实现函数调用时的拦截和增强
    def __call__(self, *args, **kwargs):
        print(f"[类装饰器开始执行]：{self.fn.__name__}")
        result = self.fn(*args, **kwargs)
        print(f"[类装饰器结束执行]：{self.fn.__name__}")
        return result

# @LoggerClass 等价于 say_python = LoggerClass(say_python)
@LoggerClass
def say_python(name: str):
    print(f"hello, {name}!")
print(type(say_python)) # <class '__main__.LoggerClass'> 说明类装饰器会将原函数替换成一个类的实例
# 只要一个类实现了 __call__() 方法，就可以像函数一样被调用
say_python("Python")



# ------------------------------------------------------
# 有参类装饰器
# 1、第一层：接收装饰器参数，使用 __init__ 接收配置
# 2、第二层：接收函数，使用 __call__ 实现函数
# 3、第三层：执行函数，使用 wrapper 执行函数

class LoggerClassFactory:
    def __init__(self, level: str):
        self.level = level

    def __call__(self, fn):
        # 使用 update_wrapper 装饰器，保留被装饰函数的元信息
        wrapper = update_wrapper(self, fn)

        def wrapper(*args, **kwargs):
            print(f"[{self.level} 级别日志] 开始执行...")
            result = fn(*args, **kwargs)
            print(f"[{self.level} 级别日志] 结束执行...")
            return result
        return wrapper

# @LoggerClassFactory(level="INFO") 等价于 say_python_factory = LoggerClassFactory(level="INFO")(say_python_factory)
@LoggerClassFactory(level="INFO")
def say_python_factory(name: str):
    print(f"[事件描述]: hello, {name}!")
say_python_factory("Python")


# ------------------------------------------------------
'''
函数装饰器 vs 类装饰器
1. 函数装饰器
    - 基于函数嵌套的方式实现
    - 通常通过闭包保存状态
    - 需要使用 functools.wraps 装饰器保留被装饰函数的元信息
    - 实现相对简单，适合小型装饰器
2. 类装饰器
    - 基于类的方式实现
    - 直接通过实例属性保存状态，这使得类装饰器在需要维护较多状态时更加方便
    - 需要使用 __call__() 方法实现函数调用时的拦截和增强
    - 实现相对复杂，适合大型装饰器
'''

'''
装饰器栈顺序（类似于洋葱或是中间件）
'''
def a(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        print("a →")
        result = fn(*args, **kwargs)
        print("a ←")
        return result
    return wrapper

def b(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        print("b →")
        result = fn(*args, **kwargs)
        print("b ←")
        return result
    return wrapper

@a
@b
def f():
    print("f")
    return 1

f()
