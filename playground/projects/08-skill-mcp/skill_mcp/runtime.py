from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Callable


@dataclass(frozen=True)
class Skill:
    name: str
    version: str
    tools: tuple[str, ...]
    triggers: tuple[str, ...]
    body: str

    def allows(self, tool_name: str) -> bool:
        return tool_name in self.tools


def parse_skill(text: str) -> Skill:
    if not text.startswith("---"):
        raise ValueError("missing_front_matter")
    parts = text.split("---", 2)
    if len(parts) < 3:
        raise ValueError("missing_front_matter")
    meta: dict[str, str] = {}
    for line in parts[1].strip().splitlines():
        if ":" not in line:
            continue
        key, value = line.split(":", 1)
        meta[key.strip()] = value.strip()
    tools = tuple(item.strip() for item in meta.get("tools", "").split(",") if item.strip())
    triggers = tuple(item.strip() for item in meta.get("triggers", "").split(",") if item.strip())
    return Skill(
        name=meta["name"],
        version=meta["version"],
        tools=tools,
        triggers=triggers,
        body=parts[2].strip(),
    )


def load_skill(path: Path) -> Skill:
    return parse_skill(path.read_text(encoding="utf-8"))


def select_skill(skills: list[Skill], text: str) -> Skill | None:
    for skill in skills:
        if any(trigger and trigger in text for trigger in skill.triggers):
            return skill
    return None


ToolHandler = Callable[[dict[str, object]], dict[str, object]]


@dataclass(frozen=True)
class ToolSpec:
    name: str
    version: str
    roles: frozenset[str]
    handler: ToolHandler


class ToolRegistry:
    def __init__(self) -> None:
        self._tools: dict[str, ToolSpec] = {}
        self.calls: list[str] = []

    def register(self, spec: ToolSpec) -> None:
        self._tools[spec.name] = spec

    def list_tools(self) -> list[dict[str, str]]:
        return [
            {"name": spec.name, "version": spec.version}
            for spec in self._tools.values()
        ]

    def call(self, name: str, arguments: dict[str, object], *, role: str) -> dict[str, object]:
        spec = self._tools.get(name)
        if spec is None:
            return {"ok": False, "error": "unknown_tool"}
        if role not in spec.roles:
            return {"ok": False, "error": "unauthorized", "version": spec.version}
        self.calls.append(name)
        result = spec.handler(arguments)
        return {**result, "version": spec.version, "ok": bool(result.get("ok", True))}


class McpServer:
    def __init__(self, registry: ToolRegistry) -> None:
        self.registry = registry

    def handle(self, message: dict[str, object]) -> dict[str, object]:
        method = str(message.get("method") or "")
        request_id = message.get("id")
        if method == "tools/list":
            return {"jsonrpc": "2.0", "id": request_id, "result": {"tools": self.registry.list_tools()}}
        if method == "tools/call":
            params = message.get("params")
            if not isinstance(params, dict):
                params = {}
            arguments = params.get("arguments")
            if not isinstance(arguments, dict):
                arguments = {}
            role = str(params.get("role") or "")
            outcome = self.registry.call(str(params.get("name") or ""), arguments, role=role)
            return {"jsonrpc": "2.0", "id": request_id, "result": outcome}
        return {
            "jsonrpc": "2.0",
            "id": request_id,
            "error": {"code": -32601, "message": "method_not_found"},
        }


class McpClient:
    """Host-side client. The role is fixed by the caller, not by model arguments."""

    def __init__(self, server: McpServer, role: str, *, budget: int = 4) -> None:
        self.server = server
        self.role = role
        self.budget = budget
        self.used = 0
        self._next_id = 1

    def list_tools(self) -> list[dict[str, str]]:
        response = self.server.handle({"jsonrpc": "2.0", "id": self._id(), "method": "tools/list"})
        result = response.get("result")
        if not isinstance(result, dict):
            return []
        tools = result.get("tools")
        if not isinstance(tools, list):
            return []
        return [item for item in tools if isinstance(item, dict)]

    def call_tool(
        self,
        name: str,
        arguments: dict[str, object],
        skill: Skill | None = None,
    ) -> dict[str, object]:
        if skill is not None and not skill.allows(name):
            return {
                "ok": False,
                "error": "skill_forbids_tool",
                "skill_version": skill.version,
            }
        if self.used >= self.budget:
            return {"ok": False, "error": "budget_exceeded", "skill_version": None if skill is None else skill.version}
        self.used += 1
        response = self.server.handle(
            {
                "jsonrpc": "2.0",
                "id": self._id(),
                "method": "tools/call",
                "params": {"name": name, "arguments": arguments, "role": self.role},
            }
        )
        result = response.get("result")
        return result if isinstance(result, dict) else {"ok": False, "error": "bad_response"}

    def _id(self) -> int:
        value = self._next_id
        self._next_id += 1
        return value


def smoke_skill(skill: Skill, registry: ToolRegistry, *, role: str) -> dict[str, object]:
    missing = [name for name in skill.tools if name not in registry._tools]
    probe = None
    if skill.tools:
        probe = registry.call(skill.tools[0], {"path": "note.txt"}, role=role)
    forbidden = registry.call("shell", {"command": "pytest"}, role=role)
    return {
        "ok": not missing and bool(probe and probe.get("ok")) and forbidden.get("error") == "unauthorized",
        "version": skill.version,
        "missing": missing,
        "probe": probe,
        "forbidden": forbidden,
    }
