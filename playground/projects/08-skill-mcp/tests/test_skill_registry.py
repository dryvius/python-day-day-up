# 这个文件在学：技能怎样从 Markdown 抬头读成结构化对象，以及名册怎样处理依赖。
# 旧文件没有可选字段时，说明、权限、依赖和示例保持空，不会被猜出来。
# permissions 只是另一份工具清单，不会把连接角色改成管理员。
# 触发词撞车时，选择仍返回先装入的那份，冲突另外记下来。

from pathlib import Path

import pytest

from skill_mcp import Skill, SkillRegistry, StateError, load_skill, parse_skill
from skill_mcp.agent import build_registry
from skill_mcp.runtime import McpClient, McpServer

ROOT = Path(__file__).resolve().parents[1]


def _skill(
    name: str,
    *,
    triggers: tuple[str, ...] = ("总结",),
    tools: tuple[str, ...] = ("read_file",),
    requires: tuple[str, ...] = (),
    permissions: tuple[str, ...] = (),
) -> Skill:
    return Skill(
        name=name,
        version="1.0.0",
        tools=tools,
        triggers=triggers,
        body="body",
        requires=requires,
        permissions=permissions,
    )


# 仓库里的总结技能没有新可选字段，解析后这些字段都是空的。
# 工具白名单仍只认清单里的 read_file，不认 shell。
def test_old_front_matter_leaves_optional_fields_empty() -> None:
    summarize = load_skill(ROOT / "skills" / "summarize" / "SKILL.md")
    assert summarize.description == ""
    assert summarize.permissions == ()
    assert summarize.requires == ()
    assert summarize.examples == ()
    assert summarize.allows("read_file")
    assert not summarize.allows("shell")


# 新抬头能读出说明、权限、依赖和示例。有权限清单时，工具还必须出现在这份清单里。
# 声明了 shell 也不会授予连接角色；读者去调用 shell 仍然是 unauthorized。
def test_optional_fields_parse_and_permissions_do_not_grant_a_role() -> None:
    text = """---
name: extra
version: 2.0.0
description: a short note
tools: read_file, shell
permissions: shell
requires: summarize
examples: 总结 note.txt
triggers: 总结
---

正文
"""
    parsed = parse_skill(text)
    assert parsed.description == "a short note"
    assert parsed.permissions == ("shell",)
    assert parsed.requires == ("summarize",)
    assert parsed.examples == ("总结 note.txt",)
    assert not parsed.allows("read_file")
    assert parsed.allows("shell")

    tools = build_registry()
    outcome = McpClient(McpServer(tools), role="reader").call_tool(
        "shell",
        {"command": "pytest"},
        skill=parsed,
    )
    assert outcome["error"] == "unauthorized"
    assert tools.calls == []


# 依赖的父技能还没装入时，子技能不能登记；仍被别人依赖的技能也不能先卸下。
# 两个技能都写了“总结”时，select 返回先装入的那份，conflicts() 记下这一对。
def test_registry_requires_unload_and_trigger_conflicts() -> None:
    registry = SkillRegistry()
    with pytest.raises(StateError, match="missing_skill_dependency"):
        registry.load(_skill("child", requires=("parent",)))
    assert registry.get("child") is None

    registry.load(_skill("parent", triggers=("父",)))
    registry.load(_skill("child", requires=("parent",), triggers=("总结",)))
    registry.load(_skill("other", triggers=("总结", "别的")))
    assert registry.select("请总结 note.txt") is not None
    assert registry.select("请总结 note.txt").name == "child"
    assert registry.conflicts() == [{"trigger": "总结", "first": "child", "second": "other"}]

    with pytest.raises(StateError, match="skill_still_required"):
        registry.unload("parent")
    registry.unload("other")
    registry.unload("child")
    registry.unload("parent")
    assert registry.get("parent") is None
    assert registry.select("请总结 note.txt") is None
    with pytest.raises(StateError, match="skill_not_loaded"):
        registry.unload("parent")
