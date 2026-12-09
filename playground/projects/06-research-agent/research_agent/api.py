# 学习路线：Project 6 · Research Agent 的 HTTP 入口。
# 创建任务立刻返回 202，真正研究在后台 Worker 里跑；客户端用 GET 轮询状态。
# 幂等键重复且内容一致时返回原任务并标出重放，不再入队一次。
# 审批、撤销、按命名空间清空，都把错误变成明确的 HTTP 状态，不在接口里吞掉。
# 应用启动时拉起 Worker，关闭时取消任务，避免进程退出后队列还在空转。

from __future__ import annotations

from contextlib import asynccontextmanager
from datetime import UTC, datetime
from typing import Any

from fastapi import FastAPI, HTTPException, Query, Request, status

from research_agent.core import (
    IdempotencyConflict,
    JobNotFound,
    JobRunner,
    JobStore,
    build_services,
)
from research_agent.models import CreateJobRequest, NamespaceRequest


def _services(request: Request) -> tuple[JobStore, JobRunner]:
    return request.app.state.store, request.app.state.runner


# 组装 FastAPI：生命周期里启动和停止 Worker，路由只转调仓库和执行器。
def create_app() -> FastAPI:
    store, runner = build_services()

    # 进程活着时 Worker 在跑；退出时先停 Worker，再结束应用。
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        app.state.store = store
        app.state.runner = runner
        await runner.start()
        try:
            yield
        finally:
            await runner.stop()

    app = FastAPI(title="Research Agent", version="1.0.0", lifespan=lifespan)

    # 接受一份研究。202 表示已入队或命中幂等重放，不表示报告已经写完。
    @app.post("/v1/jobs", status_code=status.HTTP_202_ACCEPTED)
    async def create_job(payload: CreateJobRequest, request: Request) -> dict[str, Any]:
        active_store, active_runner = _services(request)
        try:
            job, replayed = active_store.create(payload)
        except IdempotencyConflict as exc:
            # 失败不覆盖：同一幂等键但内容不同，409，不替换已有任务。
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        except ValueError as exc:
            # 命名空间已撤销时拒绝新建，410，不另开一份研究。
            raise HTTPException(status_code=410, detail=str(exc)) from exc
        if not replayed:
            # 停止条件：重复提交且内容一致时不再入队，避免同一研究跑两遍。
            await active_runner.enqueue(job)
        response = job.to_public()
        response["idempotent_replay"] = replayed
        return response

    # 按任务编号和命名空间查询公开状态。空间不匹配时仓库会当成不存在。
    @app.get("/v1/jobs/{job_id}")
    async def get_job(
        job_id: str,
        request: Request,
        namespace: str = Query(pattern=r"^[a-zA-Z0-9_-]{1,64}$"),
    ) -> dict[str, Any]:
        active_store, _ = _services(request)
        try:
            return active_store.get(job_id, namespace).to_public()
        except JobNotFound as exc:
            raise HTTPException(status_code=404, detail="job_not_found") from exc

    # 批准当前等待人工的那一步，并让任务重新排队。不是等待中则 409。
    @app.post("/v1/jobs/{job_id}/approve", status_code=status.HTTP_202_ACCEPTED)
    async def approve_job(
        job_id: str,
        payload: NamespaceRequest,
        request: Request,
    ) -> dict[str, Any]:
        _, active_runner = _services(request)
        try:
            job = await active_runner.approve(job_id, payload.namespace)
            return job.to_public()
        except JobNotFound as exc:
            raise HTTPException(status_code=404, detail="job_not_found") from exc
        except ValueError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc

    # 撤销单份未结束的任务。找不到或空间不对时返回 404。
    @app.post("/v1/jobs/{job_id}/revoke")
    async def revoke_job(
        job_id: str,
        payload: NamespaceRequest,
        request: Request,
    ) -> dict[str, Any]:
        active_store, _ = _services(request)
        try:
            return active_store.revoke(job_id, payload.namespace).to_public()
        except JobNotFound as exc:
            raise HTTPException(status_code=404, detail="job_not_found") from exc

    # 撤销整个命名空间里尚未结束的任务，返回被改掉的任务数。
    @app.post("/v1/namespaces/{namespace}/revoke")
    async def revoke_namespace(namespace: str, request: Request) -> dict[str, Any]:
        active_store, _ = _services(request)
        return {"namespace": namespace, "revoked_jobs": active_store.revoke_namespace(namespace)}

    # 清掉该空间已过期的任务，以及早于当前时间的备注。
    @app.delete("/v1/namespaces/{namespace}/expired")
    async def purge_expired(namespace: str, request: Request) -> dict[str, Any]:
        active_store, _ = _services(request)
        return {
            "namespace": namespace,
            "purged_jobs": active_store.purge_expired(namespace),
            "purged_notes": active_store.memory.purge_before(namespace, datetime.now(UTC)),
        }

    return app


# 导入模块时就建好应用，方便 uvicorn research_agent.api:app 直接启动。
app = create_app()
