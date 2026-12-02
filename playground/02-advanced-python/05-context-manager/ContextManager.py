# 上下文管理器
# 本质：是一种资源生命周期管理机制，进入某个操作之前执行初始化逻辑，离开这个操作时，无论是否发生异常，都执行清理逻辑
# 核心价值：把清理逻辑绑定到作用域结束
# Python 提供了 with 语句和上下文管理机制

from contextlib import contextmanager, asynccontextmanager, ContextDecorator, ExitStack
import asyncio

# ------------------------------------------------------
# with 协议
# with 把手写 try/finally 模式收成固定的语法：进入时准备，离开时清理

# __enter__() 为进入上下文，返回值会被赋值给 as 后面的变量
# __exit__() 为退出上下文，返回值会控制异常是否继续传播，True 表示异常被捕获，不向外传播；False/None 表示异常继续向外传播
#      - exc_type: 异常类型，例如 ValueError
#      - exc_value: 异常对象，包含异常信息
#      - traceback: 异常追踪信息

'''
语法：
with EXPR as VAR:
    BODY

描述：
1. EXPR 产生一个上下文管理器对象（实现了协议）
2. as VAR 可选，把 __enter__ 的返回值绑到名字上
3. BODY 真正使用资源的代码块，块结束（任何方式）的时候都会触发清理，调用 __exit__ 方法（负责清理）
'''

class MyContextBaseManager:
    def __enter__(self):
        print("[上下文管理器]: 进入上下文...")
        # return 值会被赋值给 as 后面的变量
        return self

    # 只要 __enter__ 返回了，就一定会执行 __exit__
    def __exit__(self, exc_type, exc_value, traceback):
        print("[上下文管理器]: 退出上下文...")

with MyContextBaseManager() as cm:
    print("开始执行业务逻辑...")



# ------------------------------------------------------
# 简单版自定义异常上下文管理
# 如果 __enter__() 自己执行失败，__exit__() 是不会被调用的

class MyContextErrorSimpleManager:
    def __enter__(self):
        print("[简单版自定义异常上下文管理]: 进入上下文...")
        return self

    def __exit__(self, exc_type, exc_value, traceback):
        if exc_type is None:
            print("[简单版自定义异常上下文管理]: 正常退出")
        else:
            print("[简单版自定义异常上下文管理]: 异常退出")
            print(f"[简单版自定义异常上下文管理]: 异常类型: {exc_type}")
            print(f"[简单版自定义异常上下文管理]: 异常对象: {exc_value}")
            print(f"[简单版自定义异常上下文管理]: 异常追踪: {traceback}")
        # 返回值会控制异常是否继续传播，True 表示异常被捕获，不向外传播；False/None 表示异常继续向外传播
        return False

with MyContextErrorSimpleManager() as cm:
    print("开始执行业务逻辑...")
    # raise ValueError("简单版自定义异常上下文管理测试异常")



# ------------------------------------------------------
# 简单版数据库连接器
# 业务实现：进入 with 时建立数据库连接，业务代码可以使用连接，退出 with 时自动关闭连接，如果业务代码发生异常，也要关闭连接

class MyContextSimpleDataBaseManager:
    def __init__(self, host):
        self.host = host
        self.connection = None

    def excute(self, sql):
        print(f'[简单版数据库连接器]: 正在执行 SQL: {sql}')

    def __enter__(self):
        print(f'[简单版数据库连接器]: 正在连接数据库 {self.host}...')
        self.connection = '数据库连接对象'
        print(f'[简单版数据库连接器]: 数据库 {self.host} 连接成功')
        return self

    def __exit__(self, exc_type, exc_value, traceback):
        if exc_type is None:
            print(f'[简单版数据库连接器]: 正在关闭数据库 {self.host} 连接...')
            self.connection = None
            print(f'[简单版数据库连接器]: 数据库 {self.host} 连接关闭')
        else:
            print('[简单版数据库连接器]: 异常退出')
            print(f'[简单版数据库连接器]: 异常类型: {exc_type}')
            print(f'[简单版数据库连接器]: 异常对象: {exc_value}')
            print(f'[简单版数据库连接器]: 异常追踪: {traceback}')
        return False

with MyContextSimpleDataBaseManager('localhost') as db:
    db.excute('SELECT * FROM users')
    # raise ValueError('简单版数据库连接器测试异常')



# ------------------------------------------------------
# 使用生成器创建上下文管理器
# python 提供了 @contextmanager 装饰器，可以方便地创建上下文管理器，实现 __enter__() 和 __exit__() 方法，不需要自己实现这两个方法

@contextmanager
def my_context_generator_manager():
    # 第一阶段：进入上下文
    print('[使用生成器创建上下文管理器]: 进入上下文...')

    # 暂停生成器，把值交给 with 语句
    # yield 语句会暂停执行，并返回值，当 with 语句结束时，会自动执行 __exit__() 方法
    yield '使用生成器创建上下文管理器正在执行'

    # 第二阶段：退出上下文
    print('[使用生成器创建上下文管理器]: 退出上下文...')

with my_context_generator_manager() as cm:
    print("执行代码块业务...")
    print(cm) # 输出: 使用生成器创建上下文管理器正在执行



# ------------------------------------------------------
'''
类实现 vs 生成器实现
1. 类实现：
    - 通过 __enter__ 和 __exit__ 方法实现
    - 生命周期控制更加灵活
    - 状态管理可以使用实例属性
    - 适合复杂资源管理，如数据库连接、文件操作等
2.生成器实现：
    - 通过生成器 和 yield 语句实现
    - 生命周期控制更加清晰
    - 状态管理可以使用局部变量
    - 适合简单资源管理
'''

'''
Python 中创还能的上下文管理器：
1. 文件操作 open()
2. 线程锁 lock
3. 忽略指定异常 suppress()
4. 临时重定向输出 redirect_stdout()
'''



# ------------------------------------------------------
# 多个上下文管理器
# 多个上下文管理的进入顺序是从左往右，退出顺序是从右往左
# 有点类似于栈的进出顺序：后进入的资源先退出

class ConetxtA:
    def __enter__(self):
        print('[多个上下文管理器]: 进入上下文A...')
        return self

    def __exit__(self, exc_type, exc_value, traceback):
        print('[多个上下文管理器]: 退出上下文A...')
        return False

class ConetxtB:
    def __enter__(self):
        print('[多个上下文管理器]: 进入上下文B...')
        return self

    def __exit__(self, exc_type, exc_value, traceback):
        print('[多个上下文管理器]: 退出上下文B...')
        return False

with ConetxtA() as a, ConetxtB() as b:
    print('开始执行业务逻辑...')



# ------------------------------------------------------
# async with 和异步上下文管理器
# async with
# 异步上下文管理器两个特殊的方法： __aenter__() 和 __aexit__()

class AsyncContextManager:
    async def __aenter__(self):
        print(f"[异步上下文管理器]: 正在异步连接数据库...")
        await asyncio.sleep(1)
        print(f"[异步上下文管理器]: 数据库连接成功")
        return self
    
    async def __aexit__(self, exc_type, exc_value, traceback):
        print(f"[异步上下文管理器]: 正在异步关闭数据库连接...")
        await asyncio.sleep(1)
        print(f"[异步上下文管理器]: 数据库连接关闭")
        return False

async def main():
    async with AsyncContextManager() as async_cm:
        print("开始执行业务逻辑...")

asyncio.run(main())



# ------------------------------------------------------
# 使用 asynccontextmanager 装饰器创建异步上下文管理器

@asynccontextmanager
async def async_context_manager():
    print("[使用 asynccontextmanager 装饰器创建异步上下文管理器]: 进入上下文...")
    await asyncio.sleep(1)
    yield "使用 asynccontextmanager 装饰器创建异步上下文管理器正在执行"
    await asyncio.sleep(1)
    print("[使用 asynccontextmanager 装饰器创建异步上下文管理器]: 退出上下文...")

async def main():
    async with async_context_manager() as async_cm:
        print("开始执行业务逻辑...")
        print(async_cm)

asyncio.run(main())



# ------------------------------------------------------
'''
上下文管理器 vs 装饰器
1. 上下文管理器：
    - 核心逻辑：进入上下文 -> 执行业务代码 -> 退出上下文
    - 主要是增强代码块/作用域，管理代码块的生命周期，通过上下文管理协议实现
    - 使用 with 语法
    - 常用于资源管理、状态管理
2. 装饰器：
    - 核心逻辑：执行前 -> 执行函数 -> 执行后
    - 主要是增强函数，包装函数或类，通过函数包装实现
    - 使用 @ 语法
    - 常用于日志、鉴权、计时
'''

# 通过使用 ContextDecorator 类，可以使上下文管理器作为装饰器使用

class TimerContext(ContextDecorator):
    def __enter__(self):
        print("[计时器上下文管理器]: 进入上下文...")
        return self

    def __exit__(self, exc_type, exc_value, traceback):
        print("[计时器上下文管理器]: 退出上下文...")
        return False

# 作为上下文管理器使用
with TimerContext() as timer:
    print("[计时器上下文管理器]: 执行业务逻辑...")

# 作为装饰器使用
@TimerContext()
def my_function():
    print("[计时器装饰器]: 执行业务逻辑...")
my_function()



# ------------------------------------------------------
# ExitStack 可以动态管理数量不确定的上下文管理器

files = ['file1.txt', 'file2.txt', 'file3.txt']

with ExitStack() as stack:
    opend_files = []
    for path in files:
        # 1. 进入文件对象的上下文
        # 2. 将文件对象的退出操作注册到 ExitStack 中
        # 3. 当 ExitStack 退出时，会自动调用文件对象的退出操作
        file = stack.enter_context(open(path, 'r'))
        opend_files.append(file)
    print("所有文件都已打开")

for file in opend_files:
    print(file.read())