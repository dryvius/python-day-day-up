# 学习路线：Project 6 · Research Agent 的数据结构（模块 12 的任务模型）。
# 一份研究从排队、运行、等人审批，到成功、失败、超预算、撤销或过期。
# BudgetLimits 是硬顶：步数、工具次数、消耗单位都不能靠模型自己放宽。
# TERMINAL_STATUSES 表示任务已经结束，Worker 不应再把它跑下去。
# to_public 只露出对外字段，计划草稿和内部游标不进 API 响应。

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from enum import StrEnum
from typing import Any
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field


# 任务生命周期。PENDING_HUMAN 表示停在高风险步骤，等人批准后才能继续。
class JobStatus(StrEnum):
    QUEUED = "queued"
    RUNNING = "running"
    PENDING_HUMAN = "pending_human"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    BUDGET_EXCEEDED = "budget_exceeded"
    REVOKED = "revoked"
    EXPIRED = "expired"


# 已经结束的状态。Worker 看到这些状态会丢掉队列消息，不再执行。
TERMINAL_STATUSES = frozenset(
    {
        JobStatus.SUCCEEDED,
        JobStatus.FAILED,
        JobStatus.BUDGET_EXCEEDED,
        JobStatus.REVOKED,
        JobStatus.EXPIRED,
    }
)


# 单次研究的硬顶。字段带上下限，请求里不能把步数或额度放到不合理的范围。
class BudgetLimits(BaseModel):
    model_config = ConfigDict(extra="forbid")
    max_steps: int = Field(default=8, ge=1, le=50)
    max_tool_calls: int = Field(default=8, ge=1, le=50)
    max_units: int = Field(default=4_000, ge=100, le=100_000)


# 已经用掉的步数、工具次数和消耗单位。超限在执行前拦截，不在这里自动清零。
class BudgetUsage(BaseModel):
    steps: int = 0
    tool_calls: int = 0
    units: int = 0


# 创建任务的请求体。幂等键用来识别「同一次提交」，TTL 决定多久后算过期。
class CreateJobRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    topic: str = Field(min_length=3, max_length=500)
    namespace: str = Field(default="default", pattern=r"^[a-zA-Z0-9_-]{1,64}$")
    idempotency_key: str = Field(min_length=1, max_length=128)
    ttl_seconds: int = Field(default=3600, ge=30, le=604_800)
    budget: BudgetLimits = Field(default_factory=BudgetLimits)


# 审批或撤销时带上的命名空间，用来确认调用方操作的是自己的任务。
class NamespaceRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    namespace: str = Field(pattern=r"^[a-zA-Z0-9_-]{1,64}$")


# 计划中的一步：工具名、参数、风险。risk 为 high 时默认要等人批准。
@dataclass(frozen=True)
class PlanStep:
    tool: str
    arguments: dict[str, Any]
    risk: str = "low"


# 一份研究任务的全部状态。cursor 指向下一步；approved_cursor 只放行当前这一步。
@dataclass
class ResearchJob:
    topic: str
    namespace: str
    idempotency_key: str
    limits: BudgetLimits
    ttl_seconds: int
    id: str = field(default_factory=lambda: uuid4().hex)
    trace_id: str = field(default_factory=lambda: uuid4().hex)
    status: JobStatus = JobStatus.QUEUED
    created_at: datetime = field(default_factory=lambda: datetime.now(UTC))
    updated_at: datetime = field(default_factory=lambda: datetime.now(UTC))
    expires_at: datetime = field(init=False)
    usage: BudgetUsage = field(default_factory=BudgetUsage)
    plan: list[PlanStep] = field(default_factory=list)
    cursor: int = 0
    pending_tool: str | None = None
    approved_cursor: int | None = None
    materials: list[dict[str, str]] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    report: str | None = None
    error: str | None = None

    def __post_init__(self) -> None:
        self.expires_at = self.created_at + timedelta(seconds=self.ttl_seconds)

    # 刷新更新时间，让轮询方和过期判断看到最近一次状态变化。
    def touch(self) -> None:
        self.updated_at = datetime.now(UTC)

    # 对外视图：状态、预算用量、待审批动作、报告和错误。不含计划正文和材料原文。
    def to_public(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "trace_id": self.trace_id,
            "namespace": self.namespace,
            "status": self.status,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
            "expires_at": self.expires_at,
            "budget": {
                "limits": self.limits.model_dump(),
                "usage": self.usage.model_dump(),
            },
            "pending_action": self.pending_tool,
            "report": self.report,
            "error": self.error,
        }
