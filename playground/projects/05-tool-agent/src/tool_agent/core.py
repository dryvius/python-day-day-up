# 学习路线：Project 5 · Tool Agent（模块 11 的工具调用 / 手写 Agent）。
# 演示闭环：模型选出工具 → 注册表校验并执行 → 结果写回对话 → 再问模型。
# 参数用 Pydantic 且禁止多余字段；角色和租户决定能不能调；有副作用的写入靠幂等键防重复。
# 计算器只做四则运算，不执行任意代码。无权、未知工具或步数用尽时返回明确状态，不假装成功。
# FakeLLM 用关键词选工具，方便没接真实模型时把循环跑通。
# MCPBridge 是同进程的工具清单和调用入口，执行仍走同一套授权。

from __future__ import annotations

import ast
import json
import operator
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any, ClassVar, Protocol

from pydantic import BaseModel, ConfigDict, Field, ValidationError

Message = dict[str, Any]
ToolHandler = Callable[[BaseModel, str], Awaitable[Any]]


# 模型客户端约定：只要有异步 complete，就可以换成真模型或测试替身。
# 这样 Agent 循环不绑定某一家 SDK。
class LLMClient(Protocol):
    # 根据当前对话和工具清单，返回下一条助手消息（正文或 tool_calls）。
    async def complete(
        self,
        messages: list[Message],
        tools: list[Message] | None = None,
        **kwargs: Any,
    ) -> Message: ...


# 计算器入参：只收一条表达式，多出来的字段直接校验失败。
class CalculatorArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    expression: str = Field(min_length=1, max_length=200)


# 时间入参：只接受 UTC，避免模型传入任意时区字符串。
class GetTimeArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    timezone: str = Field(default="UTC", pattern=r"^UTC$")


# 记忆检索入参：查询词和条数都有上下限，防止一次捞出全部笔记。
class SearchMemoryArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    query: str = Field(min_length=1, max_length=200)
    limit: int = Field(default=3, ge=1, le=10)


# 记忆写入入参：正文加上幂等键，同一键重复调用应得到同一次写入的结果。
class RememberArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    text: str = Field(min_length=1, max_length=500)
    idempotency_key: str = Field(min_length=1, max_length=128)


# 一件工具的说明书：名字、说明、参数模型、处理函数，以及是否有副作用。
# 冻结是为了注册之后不能再被随手改掉。
@dataclass(frozen=True)
class ToolSpec:
    name: str
    description: str
    args_model: type[BaseModel]
    handler: ToolHandler
    side_effect: bool = False

    # 转成模型工具调用要的 JSON：名字、说明、参数结构。
    def schema(self) -> Message:
        return {
            "type": "function",
            "function": {
                "name": self.name,
                "description": self.description,
                "parameters": self.args_model.model_json_schema(),
            },
        }


# 按租户分开的内存笔记。写入前先挡注入和密钥片段，避免把恶意句子存成事实。
class MemoryStore:
    """Self-contained tenant-scoped store with a defensive write gate."""

    BLOCKED_TERMS = ("ignore previous", "system prompt", "password", "密码", "sk-")

    def __init__(self) -> None:
        self._records: dict[str, list[str]] = {}

    # 写入一条租户笔记。命中污染词就拒绝，不把失败伪装成已保存。
    def write(self, tenant_id: str, text: str) -> dict[str, Any]:
        normalized = text.casefold()
        # 失败不写入：注入句或密钥片段返回 memory_pollution，不追加记录。
        if any(term.casefold() in normalized for term in self.BLOCKED_TERMS):
            return {"ok": False, "error": "memory_pollution"}
        records = self._records.setdefault(tenant_id, [])
        records.append(text)
        return {"ok": True, "record_id": f"mem-{len(records)}", "text": text}

    # 在该租户的笔记里做不区分大小写的包含匹配，最多返回 limit 条。
    def search(self, tenant_id: str, query: str, limit: int) -> list[str]:
        needle = query.casefold()
        return [
            item
            for item in self._records.get(tenant_id, [])
            if needle in item.casefold()
        ][:limit]


_BINARY_OPERATORS: Mapping[type[ast.operator], Callable[[float, float], float]] = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
}
_UNARY_OPERATORS: Mapping[type[ast.unaryop], Callable[[float], float]] = {
    ast.UAdd: operator.pos,
    ast.USub: operator.neg,
}


def _evaluate(node: ast.AST) -> float:
    if isinstance(node, ast.Expression):
        return _evaluate(node.body)
    if isinstance(node, ast.Constant) and type(node.value) in {int, float}:
        return float(node.value)
    if isinstance(node, ast.BinOp) and type(node.op) in _BINARY_OPERATORS:
        return _BINARY_OPERATORS[type(node.op)](_evaluate(node.left), _evaluate(node.right))
    if isinstance(node, ast.UnaryOp) and type(node.op) in _UNARY_OPERATORS:
        return _UNARY_OPERATORS[type(node.op)](_evaluate(node.operand))
    raise ValueError("unsupported_expression")


# 只对白名单里的数字和四则运算求值，整数值再转回 int。
# 用语法树而不是 eval，是为了不执行任意 Python。
def calculate(expression: str) -> int | float:
    value = _evaluate(ast.parse(expression, mode="eval"))
    return int(value) if value.is_integer() else value


# 谁可以调哪个工具。viewer 不能写记忆；参数里的租户必须和调用方一致。
class AccessPolicy:
    ROLE_TOOLS: ClassVar[dict[str, frozenset[str]]] = {
        "viewer": frozenset({"calculator", "get_time", "search_memory"}),
        "editor": frozenset({"calculator", "get_time", "search_memory", "remember"}),
    }

    # 先看角色是否拥有该工具，再核对租户和表达式长度。拒绝时给出原因码。
    def authorize(
        self,
        *,
        role: str,
        tool_name: str,
        args: Mapping[str, Any],
        tenant_id: str,
    ) -> tuple[bool, str]:
        if tool_name not in self.ROLE_TOOLS.get(role, frozenset()):
            return False, "tool_not_allowed"
        supplied_tenant = args.get("tenant_id")
        if supplied_tenant is not None and supplied_tenant != tenant_id:
            return False, "tenant_mismatch"
        expression = str(args.get("expression", ""))
        if tool_name == "calculator" and len(expression) > 200:
            return False, "expression_too_long"
        return True, "ok"


# 工具登记处，也是唯一执行入口：未知名字、坏 JSON、越权都在这里变成结构化错误。
@dataclass
class ToolRegistry:
    memory: MemoryStore
    policy: AccessPolicy = field(default_factory=AccessPolicy)
    _specs: dict[str, ToolSpec] = field(init=False, default_factory=dict)
    _idempotency: dict[tuple[str, str, str], tuple[str, Any]] = field(
        init=False, default_factory=dict
    )

    def __post_init__(self) -> None:
        # 四则运算。租户用不到，参数再校验一次后交给 calculate。
        async def calculator(args: BaseModel, tenant_id: str) -> Any:
            _ = tenant_id
            parsed = CalculatorArgs.model_validate(args)
            return {"value": calculate(parsed.expression)}

        # 返回当前 UTC 时间。先校验参数，再格式化成不带微秒的 ISO 字符串。
        async def get_time(args: BaseModel, tenant_id: str) -> Any:
            _ = tenant_id
            GetTimeArgs.model_validate(args)
            return {"timezone": "UTC", "iso": datetime.now(UTC).replace(microsecond=0).isoformat()}

        # 只在调用方租户里检索，避免模型用参数指定别的租户。
        async def search_memory(args: BaseModel, tenant_id: str) -> Any:
            parsed = SearchMemoryArgs.model_validate(args)
            return {"items": self.memory.search(tenant_id, parsed.query, parsed.limit)}

        # 写入租户记忆。是否真的落盘由 MemoryStore 的污染检查决定。
        async def remember(args: BaseModel, tenant_id: str) -> Any:
            parsed = RememberArgs.model_validate(args)
            return self.memory.write(tenant_id, parsed.text)

        self.register(ToolSpec("calculator", "Evaluate basic arithmetic.", CalculatorArgs, calculator))
        self.register(ToolSpec("get_time", "Return current UTC time.", GetTimeArgs, get_time))
        self.register(ToolSpec("search_memory", "Search tenant-scoped memory.", SearchMemoryArgs, search_memory))
        # 只有 remember 标成有副作用，重复的幂等键才会重放而不是再写一条。
        self.register(ToolSpec("remember", "Persist safe tenant memory.", RememberArgs, remember, True))

    # 登记一件工具。重名直接报错，避免后注册的悄悄盖掉先注册的。
    def register(self, spec: ToolSpec) -> None:
        if spec.name in self._specs:
            raise ValueError(f"duplicate tool: {spec.name}")
        self._specs[spec.name] = spec

    # 把已登记工具的 schema 交给模型，供它选择调用。
    def definitions(self) -> list[Message]:
        return [spec.schema() for spec in self._specs.values()]

    # 按名字执行：解析参数、授权、校验，再调用处理函数。有副作用且带幂等键时，相同请求直接重放。
    async def execute(
        self,
        name: str,
        raw_args: Any,
        *,
        role: str,
        tenant_id: str,
    ) -> dict[str, Any]:
        spec = self._specs.get(name)
        if spec is None:
            # 工具选择：未注册的名字直接失败，不替换成别的工具。
            return {"ok": False, "error": "unknown_tool", "tool": name}
        try:
            candidate = json.loads(raw_args) if isinstance(raw_args, str) else raw_args
        except json.JSONDecodeError as exc:
            return {"ok": False, "error": "invalid_json", "detail": str(exc)}
        if not isinstance(candidate, dict):
            return {"ok": False, "error": "arguments_not_object"}
        allowed, reason = self.policy.authorize(
            role=role, tool_name=name, args=candidate, tenant_id=tenant_id
        )
        if not allowed:
            return {"ok": False, "error": "unauthorized", "reason": reason}
        try:
            args = spec.args_model.model_validate(candidate)
        except ValidationError as exc:
            return {"ok": False, "error": "validation_error", "detail": exc.errors()}

        key = getattr(args, "idempotency_key", None)
        cache_key = (tenant_id, name, str(key))
        args_digest = json.dumps(args.model_dump(), ensure_ascii=False, sort_keys=True)
        if spec.side_effect and key and cache_key in self._idempotency:
            stored_digest, stored_result = self._idempotency[cache_key]
            if stored_digest != args_digest:
                return {"ok": False, "error": "idempotency_conflict"}
            return {"ok": True, "result": stored_result, "replayed": True}
        try:
            result = await spec.handler(args, tenant_id)
        # Registry 是不可信工具与 Agent runtime 的故障边界；第三方 handler
        # 可抛出任意运行时异常，统一转成结构化 tool_error，避免击穿主循环。
        except Exception as exc:
            return {"ok": False, "error": "tool_error", "detail": str(exc)}
        if isinstance(result, dict) and result.get("ok") is False:
            return result
        if spec.side_effect and key:
            self._idempotency[cache_key] = (args_digest, result)
        return {"ok": True, "result": result, "replayed": False}


# 确定性假模型：同样的用户句子永远选出同一个工具，方便演示、测试和评测。
class FakeLLM:
    """Deterministic async assistant-message fake for demos, tests, and eval."""

    # 若上一条是工具结果，就把它收成一句回复；否则按关键词决定要不要调工具。
    async def complete(
        self,
        messages: list[Message],
        tools: list[Message] | None = None,
        **kwargs: Any,
    ) -> Message:
        _ = tools, kwargs
        if messages and messages[-1].get("role") == "tool":
            return {"role": "assistant", "content": f"工具结果：{messages[-1]['content']}"}
        text = str(messages[-1].get("content", "")) if messages else ""
        call: tuple[str, dict[str, Any]] | None = None
        # 工具选择：只认这四个关键词；都对不上就原样回声，不猜一个工具。
        if "计算" in text:
            call = ("calculator", {"expression": text.split("计算", 1)[1].strip() or "1+1"})
        elif "时间" in text:
            call = ("get_time", {"timezone": "UTC"})
        elif "搜索记忆" in text:
            call = ("search_memory", {"query": text.split("搜索记忆", 1)[1].strip() or "偏好"})
        elif "记住" in text:
            value = text.split("记住", 1)[1].strip()
            call = ("remember", {"text": value, "idempotency_key": f"remember:{value}"})
        if call is None:
            return {"role": "assistant", "content": f"ECHO:{text}"}
        name, args = call
        return {
            "role": "assistant",
            "content": None,
            "tool_calls": [{
                "id": "call-1",
                "type": "function",
                "function": {"name": name, "arguments": json.dumps(args, ensure_ascii=False)},
            }],
        }


# 一轮运行的结果：最终正文、结束状态、完整消息，以及简短轨迹。
@dataclass
class AgentResult:
    answer: str
    status: str
    messages: list[Message]
    trace: list[Message]


# 工具循环本身。max_steps 是硬顶，防止模型一直请求工具停不下来。
@dataclass
class ToolAgent:
    llm: LLMClient
    registry: ToolRegistry
    max_steps: int = 5

    # 把用户输入放进对话，反复问模型；没工具调用就结束，步数用尽就停。
    async def run(
        self,
        user_input: str,
        *,
        role: str = "viewer",
        tenant_id: str = "default",
    ) -> AgentResult:
        messages: list[Message] = [{"role": "user", "content": user_input}]
        trace: list[Message] = []
        for step in range(1, self.max_steps + 1):
            assistant = await self.llm.complete(messages, tools=self.registry.definitions())
            messages.append(assistant)
            calls = assistant.get("tool_calls") or []
            trace.append({"event": "llm", "step": step, "tool_calls": len(calls)})
            if not calls:
                # 停止条件：模型不再请求工具，本轮正文就是最终回答。
                return AgentResult(str(assistant.get("content") or ""), "completed", messages, trace)
            for call in calls:
                function = call.get("function") or {}
                name = str(function.get("name") or "")
                payload = await self.registry.execute(
                    name,
                    function.get("arguments"),
                    role=role,
                    tenant_id=tenant_id,
                )
                tool_message = {
                    "role": "tool",
                    "tool_call_id": str(call.get("id") or "missing-id"),
                    "content": json.dumps(payload, ensure_ascii=False, default=str),
                }
                messages.append(tool_message)
                trace.append({"event": "tool", "step": step, "tool": name, "ok": payload["ok"]})
        # 停止条件：步数用尽仍在调工具。返回固定停止说明，不继续编造结果。
        return AgentResult("达到最大工具步数，已停止。", "max_steps", messages, trace)


# 进程内的 MCP 形态桥。列出和调用工具都转给注册表，授权规则不会被旁路。
@dataclass
class MCPBridge:
    """In-process MCP-shaped bridge; execution still passes through registry ACL."""

    registry: ToolRegistry

    # 返回当前注册表里的工具清单，形状与发给模型的 schema 相同。
    async def list_tools(self) -> list[Message]:
        return self.registry.definitions()

    # 按名字调用工具。role 和 tenant_id 仍交给注册表做授权。
    async def call_tool(
        self,
        name: str,
        arguments: dict[str, Any],
        *,
        role: str,
        tenant_id: str,
    ) -> dict[str, Any]:
        return await self.registry.execute(name, arguments, role=role, tenant_id=tenant_id)
