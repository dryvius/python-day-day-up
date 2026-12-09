# 证明：打开的意图恢复时不会执行；同一条调用先等待批准，再执行，再重放。
# 批准请求不会被记成 completed。trace 里没有整段对话，也没有密钥原文。

from __future__ import annotations

import json

from agent_platform.checkpoint import run_tool
from agent_platform.session import Session, SessionStore
from agent_platform.tools import EXACT_COMMAND, ToolTable


def test_open_intent_stops_and_a_finished_call_replays(tmp_path) -> None:
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    store = SessionStore(tmp_path / "sessions", workspace_root=workspace)
    session = Session.create("user_1")
    session.add_turn("user", "password=secret 不应出现在 trace")
    session.begin_intent("call_open", "run_command", {"argument": EXACT_COMMAND})
    store.save(session)

    loaded = store.load(session.session_id, user_id="user_1")
    table = ToolTable(cwd=str(workspace))
    stopped = run_tool(
        loaded,
        table,
        store,
        tool_call_id="call_next",
        name="run_command",
        argument=EXACT_COMMAND,
    )
    assert stopped["stop_reason"] == "resume_needs_review"
    assert table.executed == []
    assert loaded.checkpoints[0]["phase"] == "intent"
    assert loaded.trace[-1]["status"] == "resume_needs_review"

    fresh = Session.create("user_1")
    fresh.add_turn("user", "password=secret 仍只留在对话里")
    store.save(fresh)
    pending = run_tool(
        fresh,
        table,
        store,
        tool_call_id="call_record",
        name="run_command",
        argument=EXACT_COMMAND,
    )
    assert pending["stop_reason"] == "waiting_approval"
    assert pending["executed"] is False
    assert table.executed == []
    assert fresh.completed_result("call_record") is None
    assert fresh.checkpoints[0]["phase"] == "waiting_approval"
    approval_id = str(pending["result"]["approval_id"])
    assert fresh.checkpoints[0]["approval_id"] == approval_id
    table.broker.approve(approval_id)
    assert fresh.checkpoints[0]["phase"] == "waiting_approval"
    done = run_tool(
        fresh,
        table,
        store,
        tool_call_id="call_record",
        name="run_command",
        argument=EXACT_COMMAND,
        approval_id=approval_id,
    )
    assert done["stop_reason"] == "completed"
    assert done["executed"] is True
    assert table.executed == [EXACT_COMMAND]
    assert fresh.checkpoints[0]["phase"] == "completed"
    replayed = run_tool(
        fresh,
        table,
        store,
        tool_call_id="call_record",
        name="run_command",
        argument=EXACT_COMMAND,
        approval_id=approval_id,
    )
    assert replayed["stop_reason"] == "replayed"
    assert table.executed == [EXACT_COMMAND]
    long_argument = "password=hunter2 " + ("y" * 120)
    noted = run_tool(
        fresh,
        table,
        store,
        tool_call_id="call_note",
        name="read_note",
        argument=long_argument,
    )
    assert noted["stop_reason"] == "completed"
    assert table.executed == [EXACT_COMMAND]
    logged = json.dumps({"trace": fresh.trace, "checkpoints": fresh.checkpoints}, ensure_ascii=False)
    assert "hunter2" not in logged
    assert "password=hunter2" not in logged
    assert "password=secret" not in logged
    assert "password=[redacted]" in logged
    assert "不应出现在 trace" not in json.dumps(loaded.trace, ensure_ascii=False)
    assert "...[truncated]" in logged
    assert fresh.turns[-1].text.startswith("password=secret")
