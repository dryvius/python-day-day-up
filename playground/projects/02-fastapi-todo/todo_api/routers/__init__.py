# routers 包只放 HTTP 路由：负责 URL、状态码和请求体，不直接写 SQL。
# 待办相关的路径都在 todos.py。业务判断放在 services，避免接口层越写越厚。
# 这个文件本身没有导出内容，它的作用是让 Python 把 routers 当成一个包。
# 新增一组接口时，在这里旁边加新模块，而不是把所有路径堆进一个文件。
"""HTTP router package."""
