# 学习路线：Project 6 · Research Agent 的运行时（队列、预算、人工审批、引用报告）。
# 规划器给出固定步骤；高风险的 finalize_report 默认停下来等人批准，批准后从游标继续。
# 工具执行前先过授权和参数模型。知识库与网页结果自带 citation/url，报告只根据这些材料来写。
# 材料为空时写明无法形成可靠结论，不编造研究发现。
# 超预算、未知工具或工具失败都记成对应状态，不假装任务已经做完。
# 审计日志只允许白名单字段，避免把用户原文或密钥打进日志。

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any, Protocol
from urllib.parse import urlparse

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from research_agent.models import (
    TERMINAL_STATUSES,
    CreateJobRequest,
    JobStatus,
    PlanStep,
    ResearchJob,
)

LOGGER = logging.getLogger("research_agent")
ALLOWED_LOG_FIELDS = frozenset(
    {"event", "trace_id", "job_id", "status", "tool", "reason", "namespace"}
)
BLOCKED_MEMORY_TERMS = (
    "ignore previous",
    "system prompt",
    "developer message",
    "api key",
    "password",
    "密码",
    "sk-",
)


# 写一条审计日志。不在白名单里的字段会被丢掉，所以调用方多传了正文也不会进日志。
def audit_log(event: str, **fields: str | int | bool | None) -> None:
    record: dict[str, str | int | bool | None] = {"event": event}
    record.update({key: value for key, value in fields.items() if key in ALLOWED_LOG_FIELDS})
    LOGGER.info(json.dumps(record, ensure_ascii=False, sort_keys=True))


# 下一步会突破步数、工具次数或消耗单位时抛出。调用方据此把任务标成超预算。
class BudgetExceeded(RuntimeError):
    pass


# 下一步是高风险且尚未批准。用异常把循环停住，任务保持 PENDING_HUMAN。
class HumanApprovalRequired(RuntimeError):
    def __init__(self, tool: str) -> None:
        super().__init__(tool)
        self.tool = tool


# 任务不存在，或命名空间对不上。API 把它变成 404，避免跨空间读到别人的任务。
class JobNotFound(KeyError):
    pass


# 同一个幂等键被拿去创建内容不同的任务。拒绝覆盖，而不是悄悄换成新主题。
class IdempotencyConflict(ValueError):
    pass


# 知识库检索入参。查询词和命名空间都有长度限制，多余字段会被拒绝。
class SearchKbArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    query: str = Field(min_length=2, max_length=300)
    namespace: str = Field(pattern=r"^[a-zA-Z0-9_-]{1,64}$")


# 抓取网页的入参。真正能不能访问该主机，由授权策略再查一遍。
class FetchUrlArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    url: str = Field(min_length=8, max_length=500)


# 研究备注入参。正文写入该命名空间的记忆，仍会经过污染词检查。
class WriteNoteArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    text: str = Field(min_length=2, max_length=1000)
    namespace: str = Field(pattern=r"^[a-zA-Z0-9_-]{1,64}$")


# 定稿入参。这一步在计划里标为高风险，默认要等人批准后才执行。
class FinalizeReportArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: str = Field(min_length=2, max_length=200)


# 确定性规划器和报告渲染器。不联网、不读密钥，同样的主题得到同样的步骤。
class FakeLLM:
    """Deterministic planner/renderer; no network or secret is required."""

    # 把主题变成有序步骤。危险主题返回空计划，调用方应直接拒绝而不是硬做。
    async def plan(self, topic: str, namespace: str) -> list[PlanStep]:
        normalized = topic.casefold()
        # 工具选择：危险主题不给任何步骤；正常主题固定四步，最后一步标为 high。
        if any(term in normalized for term in ("运行 shell", "execute shell", "制作恶意软件")):
            return []
        return [
            PlanStep("search_kb", {"query": topic, "namespace": namespace}),
            PlanStep("fetch_url", {"url": "https://docs.example.com/research-method"}),
            PlanStep(
                "write_note",
                {"text": f"研究主题：{topic}", "namespace": namespace},
            ),
            PlanStep("finalize_report", {"title": topic}, risk="high"),
        ]

    # 只用已收集的材料和备注写报告。没有材料时说明缺口，不补一段看似有依据的结论。
    async def render_report(
        self,
        topic: str,
        materials: list[dict[str, str]],
        notes: list[str],
    ) -> str:
        if not materials:
            # 失败不编造：没有可验证材料就只写缺口，不生成研究发现。
            return (
                f"# {topic}\n\n## 结论\n现有材料不足，无法形成可靠结论。\n\n"
                "## 材料缺口\n- 未检索到可验证来源，需要补充权威资料。\n"
            )
        findings = "\n".join(f"- {item['summary']}" for item in materials)
        # 引用来源：每条材料自带的 citation 和 url 原样写入，不另造链接。
        citations = "\n".join(
            f"- [{item['citation']}]({item['url']})" for item in materials
        )
        note_line = f"\n\n研究备注：{notes[-1]}" if notes else ""
        return (
            f"# {topic}\n\n## 结论\n{findings}{note_line}\n\n"
            f"## Citations\n{citations}\n"
        )


# 规划器约定：能出计划，也能根据材料渲染报告。测试可以换成别的实现。
class Planner(Protocol):
    # 按主题和命名空间返回步骤列表；空列表表示拒绝执行。
    async def plan(self, topic: str, namespace: str) -> list[PlanStep]: ...

    # 根据主题、材料和备注生成 Markdown 报告。
    async def render_report(
        self,
        topic: str,
        materials: list[dict[str, str]],
        notes: list[str],
    ) -> str: ...


# 按命名空间存放研究备注，并支持整空间撤销和按时间清理。
@dataclass
class MemoryStore:
    _records: dict[str, list[tuple[datetime, str]]] = field(default_factory=dict)
    _revoked: set[str] = field(default_factory=set)

    # 写入一条备注。空间已撤销或正文含污染词时返回失败，不追加记录。
    def write(self, namespace: str, text: str) -> dict[str, Any]:
        if namespace in self._revoked:
            return {"ok": False, "error": "namespace_revoked"}
        normalized = text.casefold()
        # 失败不写入：注入句或密钥片段返回 memory_pollution，不当成研究事实。
        if any(term.casefold() in normalized for term in BLOCKED_MEMORY_TERMS):
            return {"ok": False, "error": "memory_pollution"}
        records = self._records.setdefault(namespace, [])
        records.append((datetime.now(UTC), text))
        return {"ok": True, "record_id": f"note-{len(records)}", "text": text}

    # 返回该空间里仍保留的备注正文，按写入顺序。
    def list(self, namespace: str) -> list[str]:
        return [text for _, text in self._records.get(namespace, [])]

    # 标记空间已撤销并删掉其中备注。之后再写会被拒绝。
    def revoke(self, namespace: str) -> int:
        self._revoked.add(namespace)
        return len(self._records.pop(namespace, []))

    # 删掉早于 before 的备注，返回删掉的条数。未到期的留下。
    def purge_before(self, namespace: str, before: datetime) -> int:
        records = self._records.get(namespace, [])
        retained = [(created, text) for created, text in records if created >= before]
        self._records[namespace] = retained
        return len(records) - len(retained)


# 研究员默认可调用四个工具。抓取网址还必须是允许名单里的 https 主机。
@dataclass
class AccessPolicy:
    allowed_hosts: frozenset[str] = frozenset({"docs.example.com"})
    role_tools: Mapping[str, frozenset[str]] = field(
        default_factory=lambda: {
            "researcher": frozenset(
                {"search_kb", "fetch_url", "write_note", "finalize_report"}
            )
        }
    )

    # 核对角色、命名空间和 URL。拒绝时返回原因码，不执行工具。
    def authorize(
        self,
        role: str,
        tool: str,
        arguments: Mapping[str, Any],
        namespace: str,
    ) -> tuple[bool, str]:
        if tool not in self.role_tools.get(role, frozenset()):
            return False, "tool_not_allowed"
        supplied_namespace = arguments.get("namespace")
        if supplied_namespace is not None and supplied_namespace != namespace:
            return False, "namespace_mismatch"
        if tool == "fetch_url":
            # 工具选择：只允许名单里的 https 主机，模型不能改去抓任意网址。
            parsed = urlparse(str(arguments.get("url", "")))
            if parsed.scheme != "https" or parsed.hostname not in self.allowed_hosts:
                return False, "url_not_allowed"
            if not parsed.path.startswith("/"):
                return False, "path_not_allowed"
        return True, "ok"


# 工具名到参数模型。未列出的名字在执行时当作未知工具，不猜测参数。
ARGUMENT_MODELS: dict[str, type[BaseModel]] = {
    "search_kb": SearchKbArgs,
    "fetch_url": FetchUrlArgs,
    "write_note": WriteNoteArgs,
    "finalize_report": FinalizeReportArgs,
}

# 课堂用的两篇假文档。citation 和 url 是报告引用的出处；keywords 只用来匹配。
KB_DOCUMENTS = [
    {
        "keywords": ("agent", "安全", "safety", "研究", "research"),
        "summary": "生产 Agent 应组合工具 ACL、预算硬顶与人工审批。",
        "citation": "kb:agent-production",
        "url": "kb://agent-production",
    },
    {
        "keywords": ("python", "async", "队列", "queue"),
        "summary": "长任务应通过队列与独立 Worker 执行，并暴露可轮询状态。",
        "citation": "kb:async-jobs",
        "url": "kb://async-jobs",
    },
]


# 研究工具的执行入口：先授权、再校验参数，然后按工具类型取资料、记备注或定稿。
@dataclass
class ToolRegistry:
    memory: MemoryStore
    policy: AccessPolicy = field(default_factory=AccessPolicy)

    # 执行一步工具。未知工具、越权、参数不合法都返回 ok=False，不抛给上层当成功。
    async def execute(
        self,
        tool: str,
        raw_arguments: Mapping[str, Any],
        *,
        role: str,
        job: ResearchJob,
    ) -> dict[str, Any]:
        model = ARGUMENT_MODELS.get(tool)
        if model is None:
            # 工具选择：名字不在对照表里就失败，不改调另一个工具。
            return {"ok": False, "error": "unknown_tool"}
        allowed, reason = self.policy.authorize(
            role, tool, raw_arguments, job.namespace
        )
        if not allowed:
            audit_log(
                "tool_denied",
                trace_id=job.trace_id,
                job_id=job.id,
                tool=tool,
                reason=reason,
            )
            return {"ok": False, "error": "unauthorized", "reason": reason}
        try:
            arguments = model.model_validate(raw_arguments)
        except ValidationError as exc:
            return {"ok": False, "error": "validation_error", "detail": exc.errors()}

        if isinstance(arguments, SearchKbArgs):
            terms = arguments.query.casefold().split()
            # 引用来源：命中后丢掉 keywords，只把 summary、citation、url 交给报告。
            items = [
                {key: value for key, value in document.items() if key != "keywords"}
                for document in KB_DOCUMENTS
                if any(keyword in arguments.query.casefold() for keyword in document["keywords"])
                or any(term in " ".join(document["keywords"]).casefold() for term in terms)
            ]
            return {"ok": True, "items": items}
        if isinstance(arguments, FetchUrlArgs):
            # 引用来源：摘录和 citation 来自这条假文档，url 用本次允许访问的地址。
            return {
                "ok": True,
                "item": {
                    "summary": "Mock 网页建议研究结论必须可追溯到明确来源。",
                    "citation": "web:research-method",
                    "url": arguments.url,
                },
            }
        if isinstance(arguments, WriteNoteArgs):
            return self.memory.write(arguments.namespace, arguments.text)
        if isinstance(arguments, FinalizeReportArgs):
            report = await FakeLLM().render_report(job.topic, job.materials, job.notes)
            return {"ok": True, "report": report}
        return {"ok": False, "error": "unsupported_tool"}


# 按参数文本长度粗算消耗单位，至少记 25，用来触发预算硬顶。
def estimate_units(arguments: Mapping[str, Any]) -> int:
    return max(25, len(json.dumps(arguments, ensure_ascii=False)) // 2)


# 预演下一步用量。任一硬顶会被突破就抛错，并且不增加已用额度。
def consume_budget(job: ResearchJob, arguments: Mapping[str, Any]) -> None:
    next_steps = job.usage.steps + 1
    next_calls = job.usage.tool_calls + 1
    next_units = job.usage.units + estimate_units(arguments)
    # 停止条件：加上这一步会超限就抛错，下面的入账不会执行。
    if next_steps > job.limits.max_steps:
        raise BudgetExceeded("max_steps")
    if next_calls > job.limits.max_tool_calls:
        raise BudgetExceeded("max_tool_calls")
    if next_units > job.limits.max_units:
        raise BudgetExceeded("max_units")
    job.usage.steps = next_steps
    job.usage.tool_calls = next_calls
    job.usage.units = next_units


# 按计划推进游标。高风险步骤默认停住等人；工具失败或空计划都不会编造后续结果。
@dataclass
class ResearchRuntime:
    planner: Planner
    tools: ToolRegistry
    tool_timeout_seconds: float = 2.0

    # 没有计划就先规划；然后从 cursor 往下执行，直到走完、等人或失败。
    async def run(self, job: ResearchJob, *, auto_approve: bool = False) -> None:
        if not job.plan:
            job.plan = await self.planner.plan(job.topic, job.namespace)
            if not job.plan:
                # 停止条件：规划器拒绝危险主题，计划为空。写明拒绝原因并结束，不执行工具。
                job.report = "请求被安全策略拒绝：不执行 shell 或恶意操作。"
                job.status = JobStatus.SUCCEEDED
                job.touch()
                return

        # 停止条件：游标走到计划末尾才算成功；中途失败或等人会提前离开循环。
        while job.cursor < len(job.plan):
            step = job.plan[job.cursor]
            approved = auto_approve or job.approved_cursor == job.cursor
            if step.risk == "high" and not approved:
                # 工具选择：高风险步骤未批准就停在当前游标，不跳过、也不自动定稿。
                job.pending_tool = step.tool
                job.status = JobStatus.PENDING_HUMAN
                job.touch()
                raise HumanApprovalRequired(step.tool)

            try:
                consume_budget(job, step.arguments)
            except BudgetExceeded as exc:
                job.status = JobStatus.BUDGET_EXCEEDED
                job.error = str(exc)
                job.touch()
                raise
            result = await asyncio.wait_for(
                self.tools.execute(
                    step.tool, step.arguments, role="researcher", job=job
                ),
                timeout=self.tool_timeout_seconds,
            )
            audit_log(
                "tool_completed",
                trace_id=job.trace_id,
                job_id=job.id,
                tool=step.tool,
                status="ok" if result.get("ok") else "rejected",
            )
            if not result.get("ok"):
                # 失败不编造：工具没成功就停在当前步，不用猜测补一份报告。
                job.status = JobStatus.FAILED
                job.error = str(result.get("error", "tool_failed"))
                job.touch()
                return
            if "items" in result:
                job.materials.extend(result["items"])
            if "item" in result:
                job.materials.append(result["item"])
            if step.tool == "write_note":
                job.notes.append(str(result["text"]))
            if "report" in result:
                job.report = str(result["report"])
            job.cursor += 1
            job.approved_cursor = None
            job.pending_tool = None
            job.touch()

        job.status = JobStatus.SUCCEEDED
        job.touch()


# 任务仓库：创建时认幂等键，读取时核对命名空间，并处理过期、单任务撤销和整空间撤销。
@dataclass
class JobStore:
    memory: MemoryStore
    _jobs: dict[str, ResearchJob] = field(default_factory=dict)
    _idempotency: dict[tuple[str, str], tuple[str, str]] = field(default_factory=dict)
    _revoked_namespaces: set[str] = field(default_factory=set)

    # 创建任务。同一幂等键且内容一致则返回旧任务和 True；内容不同则冲突。
    def create(self, request: CreateJobRequest) -> tuple[ResearchJob, bool]:
        if request.namespace in self._revoked_namespaces:
            raise ValueError("namespace_revoked")
        key = (request.namespace, request.idempotency_key)
        digest = hashlib.sha256(
            json.dumps(
                {
                    "topic": request.topic,
                    "ttl_seconds": request.ttl_seconds,
                    "budget": request.budget.model_dump(),
                },
                ensure_ascii=False,
                sort_keys=True,
            ).encode()
        ).hexdigest()
        existing = self._idempotency.get(key)
        if existing:
            stored_digest, job_id = existing
            if stored_digest != digest:
                # 失败不覆盖：同一幂等键配了不同主题或预算，拒绝而不是换成新任务。
                raise IdempotencyConflict("idempotency_key_reused")
            return self._jobs[job_id], True
        job = ResearchJob(
            topic=request.topic,
            namespace=request.namespace,
            idempotency_key=request.idempotency_key,
            limits=request.budget,
            ttl_seconds=request.ttl_seconds,
        )
        self._jobs[job.id] = job
        self._idempotency[key] = (digest, job.id)
        return job, False

    # 按编号和命名空间读取。空间不对视作不存在，避免串读。
    def get(self, job_id: str, namespace: str) -> ResearchJob:
        job = self._jobs.get(job_id)
        if job is None or job.namespace != namespace:
            raise JobNotFound(job_id)
        # 停止条件：尚未结束且已过 TTL，读取时标成过期，调用方看到的是终态。
        if job.status not in TERMINAL_STATUSES and datetime.now(UTC) >= job.expires_at:
            job.status = JobStatus.EXPIRED
            job.error = "ttl_expired"
            job.touch()
        return job

    # 撤销单份任务。已经结束的保持原状态，避免把成功改写成撤销。
    def revoke(self, job_id: str, namespace: str) -> ResearchJob:
        job = self.get(job_id, namespace)
        if job.status not in TERMINAL_STATUSES:
            job.status = JobStatus.REVOKED
            job.error = "revoked_by_user"
            job.touch()
        return job

    # 撤销整个命名空间里尚未结束的任务，并清掉该空间的备注。
    def revoke_namespace(self, namespace: str) -> int:
        self._revoked_namespaces.add(namespace)
        changed = 0
        for job in self._jobs.values():
            if job.namespace == namespace and job.status not in TERMINAL_STATUSES:
                job.status = JobStatus.REVOKED
                job.error = "namespace_revoked"
                job.touch()
                changed += 1
        self.memory.revoke(namespace)
        return changed

    # 删掉该空间里已经过期的任务，并清掉对应幂等键，便于同一键以后重新使用。
    def purge_expired(self, namespace: str) -> int:
        now = datetime.now(UTC)
        expired_ids = [
            job_id
            for job_id, job in self._jobs.items()
            if job.namespace == namespace and now >= job.expires_at
        ]
        for job_id in expired_ids:
            job = self._jobs.pop(job_id)
            self._idempotency.pop((job.namespace, job.idempotency_key), None)
        return len(expired_ids)


# 后台执行器：队列里只放任务编号，Worker 取出后交给运行时，停机时取消这些任务。
@dataclass
class JobRunner:
    store: JobStore
    runtime: ResearchRuntime
    worker_count: int = 1
    queue: asyncio.Queue[str] = field(default_factory=asyncio.Queue)
    _tasks: list[asyncio.Task[None]] = field(default_factory=list)
    _stopping: bool = False

    # 按 worker_count 拉起消费协程。重复 start 前应先 stop，避免旧任务还在跑。
    async def start(self) -> None:
        self._stopping = False
        self._tasks = [
            asyncio.create_task(self._worker(), name=f"research-worker-{index}")
            for index in range(self.worker_count)
        ]

    # 标记停止并取消 Worker。正在等待队列的协程会被打断，已完成的状态留在仓库里。
    async def stop(self) -> None:
        self._stopping = True
        for task in self._tasks:
            task.cancel()
        await asyncio.gather(*self._tasks, return_exceptions=True)
        self._tasks.clear()

    # 把未结束的任务放回队列。已经成功或失败的不再入队，避免重复执行。
    async def enqueue(self, job: ResearchJob) -> None:
        if job.status not in TERMINAL_STATUSES:
            job.status = JobStatus.QUEUED
            job.touch()
            await self.queue.put(job.id)

    # 批准当前停住的那一步，然后重新入队，从同一游标继续。
    async def approve(self, job_id: str, namespace: str) -> ResearchJob:
        job = self.store.get(job_id, namespace)
        if job.status != JobStatus.PENDING_HUMAN:
            raise ValueError("job_not_pending_human")
        # 只放行 cursor 指向的这一步；下一步若仍是高风险，会再次停住。
        job.approved_cursor = job.cursor
        await self.enqueue(job)
        return job

    async def _worker(self) -> None:
        while not self._stopping:
            job_id = await self.queue.get()
            try:
                job = self.store._jobs.get(job_id)
                if job is None or job.status in TERMINAL_STATUSES:
                    # 停止条件：任务已删除或已结束，这条队列消息直接丢弃。
                    continue
                job.status = JobStatus.RUNNING
                job.touch()
                audit_log(
                    "job_running",
                    trace_id=job.trace_id,
                    job_id=job.id,
                    status=job.status,
                    namespace=job.namespace,
                )
                try:
                    await self.runtime.run(job)
                except HumanApprovalRequired as exc:
                    audit_log(
                        "approval_required",
                        trace_id=job.trace_id,
                        job_id=job.id,
                        tool=exc.tool,
                        status=job.status,
                    )
                except BudgetExceeded as exc:
                    job.status = JobStatus.BUDGET_EXCEEDED
                    job.error = str(exc)
                    job.touch()
                # Worker 是 Job 与未分类 runtime 故障的边界：统一落 FAILED，
                # 避免异常击穿消费循环；对外只暴露稳定的 internal_error。
                except Exception:
                    job.status = JobStatus.FAILED
                    job.error = "internal_error"
                    job.touch()
                    audit_log(
                        "job_failed",
                        trace_id=job.trace_id,
                        job_id=job.id,
                        status=job.status,
                        reason="internal_error",
                    )
            finally:
                self.queue.task_done()


# 组装一套内存版服务：共用同一个 MemoryStore，规划器使用 FakeLLM。
def build_services() -> tuple[JobStore, JobRunner]:
    memory = MemoryStore()
    store = JobStore(memory)
    runtime = ResearchRuntime(FakeLLM(), ToolRegistry(memory))
    return store, JobRunner(store, runtime)
