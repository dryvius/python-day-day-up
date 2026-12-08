from pathlib import Path

from skill_mcp import McpClient, McpServer, load_skill, smoke_skill
from skill_mcp.agent import build_registry, run_skill

ROOT = Path(__file__).resolve().parents[1]


def test_skill_boundary_and_acl() -> None:
    summarize = load_skill(ROOT / "skills" / "summarize" / "SKILL.md")
    unsafe = load_skill(ROOT / "skills" / "unsafe-shell" / "SKILL.md")
    assert summarize.version == "1.0.0"
    assert summarize.allows("read_file")
    assert not summarize.allows("shell")

    outcome = run_skill("请总结 note.txt", [summarize])
    assert outcome["skill"] == "summarize"
    assert outcome["skill_version"] == "1.0.0"
    assert "token budget" in str(outcome["content"])
    assert outcome["trace"][0]["version"] == "1.2.0"
    assert outcome["calls"] == ["read_file"]

    blocked = run_skill("执行命令", [unsafe])
    assert blocked["content"] == "unauthorized"
    assert blocked["calls"] == []

    smoke = smoke_skill(summarize, build_registry(), role="reader")
    assert smoke["ok"] is True
    assert smoke["version"] == "1.0.0"


def test_model_cannot_upgrade_role_or_exceed_budget() -> None:
    summarize = load_skill(ROOT / "skills" / "summarize" / "SKILL.md")
    registry = build_registry()
    client = McpClient(McpServer(registry), role="reader", budget=1)
    listed = client.list_tools()
    assert {item["name"] for item in listed} == {"read_file", "shell"}
    first = client.call_tool("read_file", {"path": "note.txt", "role": "admin"}, skill=summarize)
    assert first["ok"] is True
    second = client.call_tool("read_file", {"path": "note.txt"}, skill=summarize)
    assert second["error"] == "budget_exceeded"
    assert registry.calls == ["read_file"]

    forbidden = McpClient(McpServer(registry), role="reader").call_tool("shell", {"command": "pytest"}, skill=summarize)
    assert forbidden["error"] == "skill_forbids_tool"
    assert registry.calls == ["read_file"]
