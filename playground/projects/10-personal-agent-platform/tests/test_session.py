# 证明：旧对话仍留在会话里，但不会进入提示词；会话文件不能放进工作区。
# 不调用模型，也不导入 Project 7、8、9。

from __future__ import annotations

import sys

import pytest

from agent_platform.errors import ConfigurationError, StateError
from agent_platform.session import Session, SessionStore


def test_prompt_keeps_a_window_and_leaves_the_history_intact() -> None:
    session = Session.create("user_1")
    session.add_turn("user", "第一轮只存在于历史里的口令 ALPHA-EARLY")
    session.add_turn("assistant", "已收到，但不进入后文提示词。")
    session.add_turn("user", "中间一轮也要留在文件里。")
    session.add_turn("assistant", "继续。")
    session.add_turn("user", "最近一轮要保留的口令 BETA-LATE")
    session.add_turn("assistant", "只把这一问一答放进提示词。")
    view = session.prompt(history_window=2)
    prompt = str(view["prompt"])
    assert "BETA-LATE" in prompt
    assert "ALPHA-EARLY" not in prompt
    assert view["omitted_turns"] == 4
    assert view["recent_turns"] == 2
    assert "省略更早的 4 轮" in prompt
    assert session.turns[0].text == "第一轮只存在于历史里的口令 ALPHA-EARLY"
    empty = session.prompt(history_window=0)
    assert "BETA-LATE" not in str(empty["prompt"])
    assert empty["omitted_turns"] == 6
    assert "没有放入提示词的历史" in str(empty["prompt"])


def test_session_file_stays_outside_the_workspace_and_one_user(tmp_path) -> None:
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    with pytest.raises(StateError, match="state_inside_workspace"):
        SessionStore(workspace / "sessions", workspace_root=workspace)
    with pytest.raises(StateError, match="state_inside_workspace"):
        SessionStore(workspace, workspace_root=workspace)
    missing = tmp_path / "missing-workspace"
    with pytest.raises(ConfigurationError, match="invalid_workspace"):
        SessionStore(tmp_path / "sessions", workspace_root=missing)

    store = SessionStore(tmp_path / "sessions", workspace_root=workspace)
    session = Session.create("user_1")
    session.add_turn("user", "要保存的一句 GAMMA-KEEP")
    path = store.save(session)
    assert path.parent == store.directory
    assert workspace not in path.parents
    loaded = store.load(session.session_id, user_id="user_1")
    assert loaded.turns[0].text == "要保存的一句 GAMMA-KEEP"
    assert "GAMMA-KEEP" in str(loaded.prompt(history_window=4)["prompt"])
    with pytest.raises(StateError, match="user_mismatch"):
        store.load(session.session_id, user_id="user_2")
    with pytest.raises(StateError, match="invalid_session_id"):
        store.load("../escape", user_id="user_1")


def test_package_does_not_import_the_other_projects() -> None:
    import agent_platform

    assert agent_platform.Session is Session
    for name in ("coding_agent", "skill_mcp", "browser_agent"):
        assert name not in sys.modules
