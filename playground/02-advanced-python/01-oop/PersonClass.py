class Person:
    ''' 这是 Person 类的类说明文档，可以通过 Person.__doc__ 访问 '''
    # __slots__ 是一个类属性，用于限制对象可以拥有的属性。如果一个类定义了 __slots__，则该类创建的对象只能拥有 __slots__ 中列出的属性，而不能拥有其他属性。
    # 如果涉及到实例的动态属性添加，需要禁用 __slots__，否则会抛出 AttributeError 异常。
    __slots__ = ("name", "age")

    # 这是一个类属性
    className = "Person"

    # 这是对象实例化时第一个调用的方法
    def __new__(cls, *args, **kwargs):
        print("__new__ 方法被调用")
        return super().__new__(cls)

    # 这是类的初始化方法
    def __init__(self, name, age):
        self.name = name
        self.age = age

    # 这是对象销毁器，定义了当对象被垃圾回收时的行为。使用 del xxx 时不会主动调用 __del__()，除非此时引用计数 == 0
    def __del__(self):
        print(f"{self.name} 对象被销毁")

    # 这是对象的打印器，定义了当对象被打印时的行为。使用 print(xxx) 时会调用 __str__()，通常用于用户可见的输出。 __str__() 返回的字符串应该是一个人类可读的描述。
    def __str__(self):
        return f"Person(name={self.name}, age={self.age})"
    
    # 这是对象的表示器，定义了当对象被表示时的行为。使用 repr(xxx) 时会调用 __repr__()，通常用于调试和开发。__repr__() 返回的字符串应该是一个合法的 Python 表达式，可以直接用于创建一个新的对象。
    def __repr__(self):
        return f"Person(name={self.name}, age={self.age})"

    # 这是对象的属性获取器，定义了当对象的属性被访问时的行为。使用 xxx.item 时会调用 __getattribute__()
    def __getattribute__(self, item):
        return object.__getattribute__(self, item)

    # 这是对象的复制器，定义了当对象被复制时的行为。使用 xxx2 = xxx1 时会调用 __copy__()
    def __copy__(self):
        return Person(self.name, self.age)
    
    # 这是对象的比较器，定义了当对象被比较时的行为。使用 xxx1 == xxx2 时会调用 __eq__()
    def __eq__(self, other):
        return self.name == other.name and self.age == other.age

    # 这是对象的哈希器，定义了当对象被哈希时的行为。使用 hash(xxx) 时会调用 __hash__()
    def __hash__(self):
        return hash((self.name, self.age))
    
    # 这是对象的迭代器，定义了当对象被迭代时的行为。使用 for xxx in xxx: 时会调用 __iter__()
    def __iter__(self):
        return iter((self.name, self.age))



    # 这是一个实例方法，self 表示当前实例本身
    def say_hello(self):
        print(f"Hello, my name is {self.name} and I am {self.age} years old.")

    # 这是一个类方法，cls 表示当前类本身
    @classmethod
    def get_class_name(cls):
        return cls.className

    # 这是一个静态方法，不需要传入 self 或 cls。静态方法可以独立于实例和类存在，通常用于工具函数或与类无关的函数。
    @staticmethod
    def get_class_name_static():
        return "这是 Person 类的静态方法"



    # 私有化属性，使用 __ 前缀，只能在类内部访问。在类外部无法正常访问，但是可以通过 object._Classname____secret 访问。
    # 这里体现的是“封装”的思想，它对于对象的属性进行访问限制，但并不是完全限制
    # 允许通过 get_secret() 方法访问和 set_secret() 方法设置处理私有属性的读取和写入
    __secret = 0

    def get_secret(self):
        if self.__secret == 0:
            return "这是私有属性"
        return self.__secret

    def set_secret(self, secret):
        if secret == 0:
            self.__secret = 0
        else:
            self.__secret = secret

    # 封装：私有化方法，使用 __ 前缀，只能在类内部访问。在类外部无法正常访问，但是可以通过 object._Classname__private_method 访问。
    def __private_method(self):
        return "这是私有方法"