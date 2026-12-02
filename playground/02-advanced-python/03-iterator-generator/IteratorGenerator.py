# 迭代协议是生成器、管道、async for 的共同底座

# iterable 是可迭代对象，就好像一本书（可以反复打开读），__iter__ 返回的是 iterator
# iterator 是迭代器，就好像一个页签（记住读到哪里了，翻完就到头了），__next__ 返回的是 value，__iter__ 返回的是自己 self
# Iterator 一定是 Iterable，但 Iterable 不一定是 Iterator

# ----------------------------------------------------
# 模拟 for
it = iter([1, 2, 3])
while True:
    try:
        x = next(it)
    # for 循环靠 StopIteration 异常退出收尾
    except StopIteration:
        break
    print(x)



# ----------------------------------------------------
# 手写最小迭代器
class MyIterator:
    def __init__(self, start: int) -> None:
        self.current = start

    def __iter__(self):
        return self

    def __next__(self) -> int:
        if self.current <= 0:
            raise StopIteration
        value = self.current
        self.current -= 1
        return value

for i in MyIterator(3):
    print(f"[自定义最小迭代器]: {i}")

# 基于 MyIterator 实现一个可多次遍历，容器每次返回新迭代器（使用工厂模式）
# 这就是 list、range 的工作方式（容器记得从哪开始，迭代器记得读到哪里）
class MyContainerFactory:
    def __init__(self, start: int) -> None:
        self.start = start

    # 核心就是每次 __iter__ 返回新建迭代器
    def __iter__(self):
        return MyIterator(self.start)



# ----------------------------------------------------
# iter(iterable) -> 内置函数，返回 iterator。也有两参数形式：iter(func, sentinel)，表示反复调用 func，直到返回 sentinel 为止
# next(iterator, default) -> 内置函数，表示耗尽时，返回 default，而不是默认的 StopIteration
it = iter([1, 2])
print(next(it)) # 1
print(next(it)) # 2
print(next(it, 0)) # 耗尽时，返回 0，而不是 StopIteration



# ----------------------------------------------------
# 生成器与 yeid
# 生成器是特殊的迭代器，通过 yield 关键字实现，每次调用 next 时，返回 yield 后面的值，直到遇到 yield 时暂停，直到下次调用 next 时，从上次暂停的地方继续执行。不需要自己手动编写 __iter__() 和 __next__() 方法

# 最小生成器函数
# my_generator 实际上是返回的 generator 对象
# 规则：1. 函数体内出现 yeid，调用它不会立刻跑完，而是返回 generator 对象；2. 每次 next(...) / for 前进，执行到下一个 yeid，把值产出，并暂停；3. 函数结束或 return，自动等价于 StopIteration
def my_generator(start: int):
    while start > 0:
        yield start
        start -= 1
for i in my_generator(3):
    print(f"[最小生成器函数]: {i}")

# 列表推导式，立刻算完，返回列表，适合一次性获取所有结果
squares_list = [x * x for x in range(5)]
print(squares_list) # [0, 1, 4, 9, 16]

# 生成器表达式，返回生成器，适合逐个获取结果（惰性求值）
squares_gen = (x * x for x in range(5))
print(squares_gen) # <generator object my_generator at 0x000001E448804840>
for i in squares_gen:
    print(f"[生成器表达式]: {i}")

# 生成器表达式相较于列表推导式，有以下优势：
# 1. 惰性求值，节省内存，不需要一次性计算所有结果，适合处理大量数据
# 2. 适合处理无限序列，不需要一次性计算所有结果，适合处理大量数据
# 3. 适合处理需要分步计算的序列，不需要一次性计算所有结果，适合处理大量数据

# 惰性求值
# 1. 延迟计算
# 2. 节省内存（生成器不需要保存所有元素，它只需要保存生成器运行所需的状态）
# 3. 可以提前停止
# 4. 数据只能被消费一次（生成器只能被遍历一次，当遍历第二遍的时候已经没有数据了），如果想重新遍历，需要重新创建生成器



# ----------------------------------------------------
# 一个完整的小例子

# 通过 yield 实现一个生成器函数
def gen_numbers():
    for i in range(5):
        print(f"正在生成数据：{i}")
        yield i * 10

# 创建生成器
generator = gen_numbers()

# 获取迭代器（生成器本身就是迭代器）
iterator = iter(generator)

# 按需获取数据
print(next(iterator))
print(next(iterator))
print(next(iterator))



# ----------------------------------------------------
# 构建数据处理管道：
#           每个生成器只负责一个数据处理环节，通过组合形成完整的数据处理流程。每个环节不需要提前处理全部数据，只有当最后 for 循环请求到一个结果时，数据才会沿着整个管道流动
# 这种设计在日志处理、ETL 数据处理、网络数据流转换等场景都很有价值

# 处理复杂的数据处理流程，可以通过多个生成器函数实现：
#           原始数据 -> 筛选有效数据 -> 过滤异常数据 -> 转换数据格式 -> 输出结果

# 1. 产生原始数据
def get_numbers():
    for i in range(1, 11):
        yield i

# 2. 筛选数据
def filter_numbers(numbers):
    for number in numbers:
        if number % 2 == 0:
            yield number

# 3. 过滤异常数据

# 4. 计算平方
def square_numbers(numbers):
    for number in numbers:
        yield number ** 2

# 组合数据处理管道
numbers = get_numbers()
numbers = filter_numbers(numbers)
numbers = square_numbers(numbers)

# 消费数据
for number in numbers:
    print('==============>', number)

