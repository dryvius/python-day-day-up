# 组装 FastAPI 应用：挂上待办路由，并给每个请求记一条完成日志。
# 用工厂函数而不是在导入时写死全部配置，测试时可以换一套设置再创建应用。
# 请求日志放在中间件里，这样每个接口不用自己记耗时和状态码。
# /health 不查数据库，只用来回答“进程还活着吗”。
"""FastAPI application factory."""

import json
import logging
import time
from collections.abc import Awaitable, Callable
from uuid import uuid4

from fastapi import FastAPI, Request, Response

from todo_api.config import get_settings
from todo_api.routers.todos import router as todos_router

LOGGER = logging.getLogger(__name__)


# 创建应用实例。路由表和中间件都在这里注册，外面只用拿到返回的 application。
def create_app() -> FastAPI:
    settings = get_settings()
    application = FastAPI(title=settings.app_name, version="1.0.0")

    # 每个 HTTP 请求前后包一层：补上请求编号，结束时记下方法、路径、状态码和耗时。
    # 调用方没传 X-Request-ID 时自己生成，方便把一次请求的日志串起来。
    @application.middleware("http")
    async def log_request(
        request: Request,
        call_next: Callable[[Request], Awaitable[Response]],
    ) -> Response:
        request_id = request.headers.get("X-Request-ID") or uuid4().hex
        started = time.perf_counter()
        response = await call_next(request)
        response.headers["X-Request-ID"] = request_id
        LOGGER.info(
            json.dumps(
                {
                    "event": "http_request_completed",
                    "request_id": request_id,
                    "method": request.method,
                    "path": request.url.path,
                    "status_code": response.status_code,
                    "latency_ms": round((time.perf_counter() - started) * 1000, 2),
                },
                ensure_ascii=False,
                sort_keys=True,
            )
        )
        return response

    # 存活检查不访问数据库：数据库挂了和进程挂了是两件不同的事。
    @application.get("/health", tags=["system"])
    def health() -> dict[str, str]:
        return {"status": "ok"}

    application.include_router(todos_router)
    return application


# 给 uvicorn todo_api.main:app 这种启动方式一个现成的应用对象。
app = create_app()
