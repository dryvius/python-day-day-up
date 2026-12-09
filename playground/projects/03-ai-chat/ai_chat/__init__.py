# ai_chat 是一个对话服务：记住会话、把上下文塞进长度预算，再去调用模型。
# 包的公开入口是 app 和 create_app，测试可以自己调用工厂，换掉模型和配置。
# 具体的打包、模型适配、流式输出分别在别的模块，这个文件只把应用对象交出去。
# __all__ 限制 import * 时带出的名字，避免把内部工具函数也暴露成公开接口。
"""AI Chat reference project."""

from ai_chat.main import app, create_app

__all__ = ["app", "create_app"]
