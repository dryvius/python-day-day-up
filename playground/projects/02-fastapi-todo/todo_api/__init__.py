# todo_api 是待办事项的 Web 接口包：用 FastAPI 提供增删改查。
# 路由、数据库和业务规则分开放，这个文件只标记“这是一个包”，不放具体逻辑。
# 启动入口在 main.py，表结构在 models.py，请求校验在 schemas.py。
# 这样改 HTTP 路径时不用去动数据库代码，反过来也一样。
"""FastAPI Todo application package."""
