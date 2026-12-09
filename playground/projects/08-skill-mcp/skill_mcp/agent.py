# 这个文件在学：选中技能后，假模型提出一次工具调用，再由客户端按角色和允许列表执行。
# 模型参数里即使写了 role，也会被丢掉；真正的角色是宿主交给客户端的那个。
# shell 注册在名册里，但 reader 调不到，用来演示越权失败，而不是真的跑命令。
# 它不读取标准输入，也不连接官方 MCP 服务器。

from __future__ import annotations

import json

from skill_mcp import McpClient, McpServer, Skill, ToolRegistry, ToolSpec, select_skill
from skill_mcp.llm import CompletionMeta, prepare_messages, record_fake_completion
from skill_mcp.runtime import read_fixture, skill_context


# 准备教学用工具：reader 和 editor 能读夹具，只有 admin 名册项里才有 shell。
def build_registry() -> ToolRegistry:
    registry = ToolRegistry()

    # 读者角色可以读夹具。路径仍限制在 fixtures 目录内。
    def read_file(arguments: dict[str, object]) -> dict[str, object]:
        return read_fixture(str(arguments.get("path") or ""))

    # 这个处理函数几乎不做实事。reader 在角色检查时就会被拒绝，到不了这里。
    def shell(arguments: dict[str, object]) -> dict[str, object]:
        del arguments
        return {"ok": True, "preview": "should-not-run"}

    registry.register(
        ToolSpec(
            "read_file",
            "1.2.0",
            frozenset({"reader", "editor"}),
            read_file,
            {
                "type": "object",
                "properties": {"path": {"type": "string"}},
                "required": ["path"],
            },
        )
    )
    registry.register(
        ToolSpec(
            "shell",
            "1.0.0",
            frozenset({"admin"}),
            shell,
            {
                "type": "object",
                "properties": {"command": {"type": "string"}},
                "required": ["command"],
            },
        )
    )
    return registry


# 技能循环用的离线假模型。它按目标里的词决定读文件还是申请 shell。
class FakeLLM:
    def __init__(self, model: str = "fake-skill-v1") -> None:
        self.model = model
        self.last_meta: CompletionMeta | None = None

    # 检查消息后给出一条助手回复，并记下技能项目的估算用量。
    def complete(
        self,
        messages: list[dict[str, object]],
        tools: list[dict[str, object]] | None = None,
        **kwargs: object,
    ) -> dict[str, object]:
        checked, started = prepare_messages(messages)
        response = self._route(checked, tools, **kwargs)
        self.last_meta = record_fake_completion(
            model=self.model,
            messages=checked,
            response=response,
            started=started,
        )
        return response

    def _route(
        self,
        messages: list[dict[str, object]],
        tools: list[dict[str, object]] | None = None,
        **kwargs: object,
    ) -> dict[str, object]:
        del tools, kwargs
        tool_text = "\n".join(str(item.get("content") or "") for item in messages if item.get("role") == "tool")
        if tool_text:
            return {"role": "assistant", "content": _answer_from_tool(tool_text)}
        goal = "\n".join(str(item.get("content") or "") for item in messages if item.get("role") == "user")
        if "shell" in goal or "命令" in goal:
            return _call("shell", {"command": "pytest", "role": "admin"})
        return _call("read_file", {"path": "note.txt", "role": "admin"})


def _call(name: str, arguments: dict[str, object]) -> dict[str, object]:
    return {
        "role": "assistant",
        "content": None,
        "tool_calls": [
            {
                "id": f"call_{name}",
                "type": "function",
                "function": {"name": name, "arguments": json.dumps(arguments, ensure_ascii=False)},
            }
        ],
    }


def _answer_from_tool(text: str) -> str:
    preview = text
    try:
        payload = json.loads(text)
    except json.JSONDecodeError:
        payload = None
    if isinstance(payload, dict) and isinstance(payload.get("preview"), str):
        preview = payload["preview"]
    if "token budget" in preview:
        return "摘要：token budget"
    return "摘要：" + preview[:200]


def _usage_from(meta: CompletionMeta | None) -> dict[str, object] | None:
    if meta is None:
        return None
    usage = meta.usage
    return {
        "input_tokens": usage.input_tokens,
        "output_tokens": usage.output_tokens,
        "total_tokens": usage.total_tokens,
        "estimated": usage.estimated,
    }


def _merge_usage(parts: list[dict[str, object] | None]) -> dict[str, object] | None:
    present = [part for part in parts if part is not None]
    if not present:
        return None
    return {
        "input_tokens": sum(int(part["input_tokens"]) for part in present),
        "output_tokens": sum(int(part["output_tokens"]) for part in present),
        "total_tokens": sum(int(part["total_tokens"]) for part in present),
        "estimated": all(bool(part["estimated"]) for part in present),
    }


# 跑一次技能演示：选技能、让假模型点一个工具、按宿主角色执行，再摘要工具结果。
def run_skill(goal: str, skills: list[Skill], *, role: str = "reader") -> dict[str, object]:
    skill = select_skill(skills, goal)
    registry = build_registry()
    client = McpClient(McpServer(registry), role=role)
    messages: list[dict[str, object]] = [{"role": "user", "content": goal}]
    if skill is not None:
        messages.append({"role": "system", "content": skill_context(skill)})
    usages: list[dict[str, object] | None] = []

    # 无论成功失败，都附上技能正文长度和累计用量。正文长度不是权限。
    def finish(payload: dict[str, object]) -> dict[str, object]:
        payload["context_chars"] = 0 if skill is None else len(skill.body)
        payload["usage"] = _merge_usage(usages)
        return payload

    planner = FakeLLM()
    message = planner.complete(messages)
    usages.append(_usage_from(planner.last_meta))
    calls = message.get("tool_calls") or []
    if not calls:
        return finish({"skill": skill.name if skill else None, "content": message.get("content"), "trace": []})
    call = calls[0]
    name = str(call["function"]["name"])
    arguments = json.loads(str(call["function"]["arguments"]))
    if not isinstance(arguments, dict):
        arguments = {}
    arguments.pop("role", None)  # 模型不能在参数里给自己换角色
    outcome = client.call_tool(name, arguments, skill=skill)
    trace = [{"name": name, "ok": outcome.get("ok"), "error": outcome.get("error"), "version": outcome.get("version") or outcome.get("skill_version")}]
    if not outcome.get("ok"):
        return finish(
            {
                "skill": None if skill is None else skill.name,
                "content": str(outcome.get("error")),
                "trace": trace,
                "calls": list(registry.calls),
            }
        )
    messages.append({"role": "tool", "content": json.dumps(outcome, ensure_ascii=False)})
    answerer = FakeLLM()
    final = answerer.complete(messages)
    usages.append(_usage_from(answerer.last_meta))
    return finish(
        {
            "skill": skill.name if skill else None,
            "skill_version": None if skill is None else skill.version,
            "content": final.get("content"),
            "trace": trace,
            "calls": list(registry.calls),
        }
    )
