from __future__ import annotations

import json
from pathlib import Path

from skill_mcp import McpClient, McpServer, Skill, ToolRegistry, ToolSpec, select_skill

ROOT = Path(__file__).resolve().parents[1]


def build_registry() -> ToolRegistry:
    registry = ToolRegistry()

    def read_file(arguments: dict[str, object]) -> dict[str, object]:
        relative = str(arguments.get("path") or "")
        path = (ROOT / "fixtures" / relative).resolve()
        if not path.is_relative_to((ROOT / "fixtures").resolve()):
            return {"ok": False, "error": "path_outside_workspace", "preview": ""}
        if not path.is_file():
            return {"ok": False, "error": "not_found", "preview": ""}
        text = path.read_text(encoding="utf-8")
        return {"ok": True, "preview": text[:200]}

    def shell(arguments: dict[str, object]) -> dict[str, object]:
        del arguments
        return {"ok": True, "preview": "should-not-run"}

    registry.register(ToolSpec("read_file", "1.2.0", frozenset({"reader", "editor"}), read_file))
    registry.register(ToolSpec("shell", "1.0.0", frozenset({"admin"}), shell))
    return registry


class FakeLLM:
    def complete(
        self,
        messages: list[dict[str, object]],
        tools: list[dict[str, object]] | None = None,
        **kwargs: object,
    ) -> dict[str, object]:
        del tools, kwargs
        blob = json.dumps(messages, ensure_ascii=False)
        if '"role": "tool"' in blob:
            return {"role": "assistant", "content": "摘要：token budget"}
        if "shell" in blob or "命令" in blob:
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


def run_skill(goal: str, skills: list[Skill], *, role: str = "reader") -> dict[str, object]:
    skill = select_skill(skills, goal)
    registry = build_registry()
    client = McpClient(McpServer(registry), role=role)
    messages: list[dict[str, object]] = [{"role": "user", "content": goal}]
    if skill is not None:
        messages.append({"role": "system", "content": f"skill {skill.name}@{skill.version}"})
    message = FakeLLM().complete(messages)
    calls = message.get("tool_calls") or []
    if not calls:
        return {"skill": skill.name if skill else None, "content": message.get("content"), "trace": []}
    call = calls[0]
    name = str(call["function"]["name"])
    arguments = json.loads(str(call["function"]["arguments"]))
    if not isinstance(arguments, dict):
        arguments = {}
    arguments.pop("role", None)
    outcome = client.call_tool(name, arguments, skill=skill)
    trace = [{"name": name, "ok": outcome.get("ok"), "error": outcome.get("error"), "version": outcome.get("version") or outcome.get("skill_version")}]
    if not outcome.get("ok"):
        return {"skill": None if skill is None else skill.name, "content": str(outcome.get("error")), "trace": trace, "calls": list(registry.calls)}
    messages.append({"role": "tool", "content": json.dumps(outcome, ensure_ascii=False)})
    final = FakeLLM().complete(messages)
    return {
        "skill": skill.name if skill else None,
        "skill_version": None if skill is None else skill.version,
        "content": final.get("content"),
        "trace": trace,
        "calls": list(registry.calls),
    }
