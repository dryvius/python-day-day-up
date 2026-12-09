# 证明：批准可以落盘再恢复；同意不等于已经执行。
# 参数用完整内容的哈希辨认。截断预览相同也不能复用批准。
# 审批记录和检查点对不上时停在人工复核，不会自动执行。

from __future__ import annotations

import hashlib
import json

import pytest

from agent_platform.approval import ApprovalStatus, argument_digest
from agent_platform.checkpoint import resolve_review, run_tool, save_approvals
from agent_platform.errors import StateError
from agent_platform.session import Session, SessionStore
from agent_platform.tools import EXACT_COMMAND, POLICY_VERSION, ToolTable


def _bind(tmp_path):
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    store = SessionStore(tmp_path / "sessions", workspace_root=workspace)
    session = Session.create("user_1")
    table = ToolTable(cwd=str(workspace))
    return workspace, store, session, table


def test_argument_digest_uses_the_full_text_not_a_preview() -> None:
    full = "a" * 80 + "ONE"
    other = "a" * 80 + "TWO"
    preview = full[:80] + "\n...[truncated]"
    assert preview == other[:80] + "\n...[truncated]"
    assert argument_digest(full) != argument_digest(other)
    assert argument_digest(full) != hashlib.sha256(preview.encode("utf-8")).hexdigest()
    canonical = json.dumps({"argument": full}, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    assert argument_digest(full) == hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def test_approval_survives_reload_and_approved_is_not_completed(tmp_path) -> None:
    _workspace, store, session, table = _bind(tmp_path)
    pending = run_tool(
        session,
        table,
        store,
        tool_call_id="call_record",
        name="run_command",
        argument=EXACT_COMMAND,
    )
    approval_id = str(pending["result"]["approval_id"])
    stored = store.load(session.session_id, user_id="user_1")
    assert stored.checkpoints[0]["phase"] == "waiting_approval"
    assert stored.approvals[0]["status"] == "pending"
    assert stored.approvals[0]["argument_hash"] == argument_digest(EXACT_COMMAND)
    assert stored.checkpoints[0]["argument_hash"] == argument_digest(EXACT_COMMAND)

    restored = ToolTable(cwd=table.cwd)
    again = run_tool(
        stored,
        restored,
        store,
        tool_call_id="call_record",
        name="run_command",
        argument=EXACT_COMMAND,
    )
    assert again["stop_reason"] == "waiting_approval"
    assert restored.executed == []
    assert len(restored.broker.export_records()) == 1

    restored.broker.approve(approval_id)
    save_approvals(stored, restored.broker, store)
    approved = store.load(session.session_id, user_id="user_1")
    assert approved.checkpoints[0]["phase"] == "waiting_approval"
    assert approved.approvals[0]["status"] == "user_approved"

    runner = ToolTable(cwd=table.cwd)
    done = run_tool(
        approved,
        runner,
        store,
        tool_call_id="call_record",
        name="run_command",
        argument=EXACT_COMMAND,
        approval_id=approval_id,
    )
    assert done["stop_reason"] == "completed"
    assert runner.executed == [EXACT_COMMAND]
    finished = store.load(session.session_id, user_id="user_1")
    assert finished.checkpoints[0]["phase"] == "completed"
    assert finished.approvals[0]["status"] == "executed"

    replay_table = ToolTable(cwd=table.cwd)
    replayed = run_tool(
        finished,
        replay_table,
        store,
        tool_call_id="call_record",
        name="run_command",
        argument=EXACT_COMMAND,
        approval_id=approval_id,
    )
    assert replayed["stop_reason"] == "replayed"
    assert replay_table.executed == []
    closed = replay_table.broker.get(approval_id)
    direct = replay_table.call("run_command", argument=EXACT_COMMAND, approval_id=approval_id, tool_call_id="call_record")
    assert closed.status is ApprovalStatus.EXECUTED
    assert direct["error"] == "approval_closed"
    assert replay_table.executed == []


def test_same_preview_cannot_reuse_an_approval(tmp_path) -> None:
    _workspace, store, session, table = _bind(tmp_path)
    original = "a" * 80 + "ONE"
    swapped = "a" * 80 + "TWO"
    pending = run_tool(session, table, store, tool_call_id="call_long", name="run_command", argument=original)
    approval_id = str(pending["result"]["approval_id"])
    table.broker.approve(approval_id)
    changed = run_tool(
        session,
        table,
        store,
        tool_call_id="call_long",
        name="run_command",
        argument=swapped,
        approval_id=approval_id,
    )
    assert changed["stop_reason"] == "argument_mismatch"
    assert table.executed == []
    assert session.checkpoints[0]["phase"] == "waiting_approval"
    raw = store.path_for(session.session_id).read_text(encoding="utf-8")
    visible = json.dumps(session.checkpoints[0]["arguments"], ensure_ascii=False)
    assert "ONE" not in visible
    assert "TWO" not in raw
    assert session.checkpoints[0]["argument_hash"] == argument_digest(original)
    assert session.approvals[0]["argument_hash"] == argument_digest(original)
    assert session.approvals[0]["command"] == original
    assert argument_digest(original) in raw
    followed = run_tool(
        session,
        table,
        store,
        tool_call_id="call_long",
        name="run_command",
        argument=original,
        approval_id=approval_id,
    )
    assert followed["stop_reason"] == "denied"
    assert table.executed == []


def test_reject_deny_and_failure_stay_distinct(tmp_path) -> None:
    _workspace, store, session, table = _bind(tmp_path)
    pending = run_tool(session, table, store, tool_call_id="call_no", name="run_command", argument=EXACT_COMMAND)
    approval_id = str(pending["result"]["approval_id"])
    table.broker.reject(approval_id)
    rejected = run_tool(
        session,
        table,
        store,
        tool_call_id="call_no",
        name="run_command",
        argument=EXACT_COMMAND,
        approval_id=approval_id,
    )
    assert rejected["stop_reason"] == "rejected"
    assert session.checkpoints[0]["phase"] == "rejected"
    assert table.executed == []
    with pytest.raises(StateError):
        table.broker.approve(approval_id)
    again = run_tool(
        session,
        table,
        store,
        tool_call_id="call_no",
        name="run_command",
        argument=EXACT_COMMAND,
        approval_id=approval_id,
    )
    assert again["stop_reason"] == "rejected"
    assert table.executed == []

    dangerous_session = Session.create("user_1")
    asked = run_tool(
        dangerous_session,
        table,
        store,
        tool_call_id="call_danger",
        name="run_command",
        argument="rm -rf /",
    )
    danger_id = str(asked["result"]["approval_id"])
    table.broker.approve(danger_id)
    denied = run_tool(
        dangerous_session,
        table,
        store,
        tool_call_id="call_danger",
        name="run_command",
        argument="rm -rf /",
        approval_id=danger_id,
    )
    assert denied["stop_reason"] == "denied"
    assert dangerous_session.checkpoints[0]["phase"] == "denied"
    assert table.executed == []

    failed_session = Session.create("user_1")
    waiting = run_tool(
        failed_session,
        table,
        store,
        tool_call_id="call_fail",
        name="run_command",
        argument=EXACT_COMMAND,
    )
    failed_id = str(waiting["result"]["approval_id"])
    table.broker.approve(failed_id)
    table.execution_error = "execution_failed"
    failed = run_tool(
        failed_session,
        table,
        store,
        tool_call_id="call_fail",
        name="run_command",
        argument=EXACT_COMMAND,
        approval_id=failed_id,
    )
    assert failed["stop_reason"] == "failed"
    assert failed_session.checkpoints[0]["phase"] == "failed"
    assert table.broker.get(failed_id).status is ApprovalStatus.FAILED
    assert table.executed == []
    table.execution_error = None
    retried = run_tool(
        failed_session,
        table,
        store,
        tool_call_id="call_fail",
        name="run_command",
        argument=EXACT_COMMAND,
        approval_id=failed_id,
    )
    assert retried["stop_reason"] == "failed"
    assert table.executed == []


def test_policy_change_is_denied_after_approval(tmp_path, monkeypatch: pytest.MonkeyPatch) -> None:
    _workspace, store, session, table = _bind(tmp_path)
    pending = run_tool(session, table, store, tool_call_id="call_policy", name="run_command", argument=EXACT_COMMAND)
    approval_id = str(pending["result"]["approval_id"])
    table.broker.approve(approval_id)
    monkeypatch.setattr("agent_platform.tools.POLICY_VERSION", POLICY_VERSION + "|changed")
    denied = run_tool(
        session,
        table,
        store,
        tool_call_id="call_policy",
        name="run_command",
        argument=EXACT_COMMAND,
        approval_id=approval_id,
    )
    assert denied["stop_reason"] == "denied"
    assert table.executed == []
    assert session.checkpoints[0]["phase"] == "denied"


def test_executing_checkpoint_is_not_run_again(tmp_path) -> None:
    _workspace, store, session, table = _bind(tmp_path)
    pending = run_tool(session, table, store, tool_call_id="call_open_run", name="run_command", argument=EXACT_COMMAND)
    approval_id = str(pending["result"]["approval_id"])
    table.broker.approve(approval_id)
    save_approvals(session, table.broker, store)
    session.checkpoints[0]["phase"] = "executing"
    session.checkpoints[0]["result"] = None
    store.save(session)
    loaded = store.load(session.session_id, user_id="user_1")
    restarted = ToolTable(cwd=table.cwd)
    stopped = run_tool(
        loaded,
        restarted,
        store,
        tool_call_id="call_open_run",
        name="run_command",
        argument=EXACT_COMMAND,
        approval_id=approval_id,
    )
    assert stopped["stop_reason"] == "resume_needs_review"
    assert restarted.executed == []
    assert loaded.checkpoints[0]["phase"] == "executing"


def test_disagreement_needs_review_and_review_does_not_execute(tmp_path) -> None:
    workspace, store, session, table = _bind(tmp_path)
    pending = run_tool(session, table, store, tool_call_id="call_pair", name="run_command", argument=EXACT_COMMAND)
    approval_id = str(pending["result"]["approval_id"])
    session.checkpoints[0]["argument_hash"] = "f" * 64
    store.save(session)
    loaded = store.load(session.session_id, user_id="user_1")
    restarted = ToolTable(cwd=str(workspace))
    mismatched = run_tool(
        loaded,
        restarted,
        store,
        tool_call_id="call_pair",
        name="run_command",
        argument=EXACT_COMMAND,
    )
    assert mismatched["stop_reason"] == "resume_needs_review"
    assert restarted.executed == []
    assert loaded.checkpoints[0]["phase"] == "resume_needs_review"

    resolved = resolve_review(
        loaded,
        restarted.broker,
        store,
        "call_pair",
        phase="failed",
        note="hashes diverged before execution",
    )
    assert resolved["executed"] is False
    assert restarted.executed == []
    assert loaded.checkpoints[0]["phase"] == "failed"
    assert loaded.checkpoints[0]["reviewed"] is True
    closed = restarted.broker.get(approval_id)
    assert closed.status is ApprovalStatus.FAILED
    assert closed.error == "closed_after_review"
    followed = run_tool(
        loaded,
        restarted,
        store,
        tool_call_id="call_pair",
        name="run_command",
        argument=EXACT_COMMAND,
        approval_id=approval_id,
    )
    assert followed["stop_reason"] == "argument_mismatch"
    assert followed["executed"] is False
    assert restarted.executed == []
    assert loaded.checkpoints[0]["phase"] == "failed"


def test_missing_or_stale_approval_is_not_replayed(tmp_path) -> None:
    _workspace, store, session, table = _bind(tmp_path)
    pending = run_tool(session, table, store, tool_call_id="call_done", name="run_command", argument=EXACT_COMMAND)
    approval_id = str(pending["result"]["approval_id"])
    table.broker.approve(approval_id)
    done = run_tool(
        session,
        table,
        store,
        tool_call_id="call_done",
        name="run_command",
        argument=EXACT_COMMAND,
        approval_id=approval_id,
    )
    assert done["executed"] is True
    session.approvals[0]["status"] = "pending"
    store.save(session)
    loaded = store.load(session.session_id, user_id="user_1")
    restarted = ToolTable(cwd=table.cwd)
    stopped = run_tool(
        loaded,
        restarted,
        store,
        tool_call_id="call_done",
        name="run_command",
        argument=EXACT_COMMAND,
        approval_id=approval_id,
    )
    assert stopped["stop_reason"] == "resume_needs_review"
    assert restarted.executed == []
    assert loaded.checkpoints[0]["phase"] == "resume_needs_review"

    lost = store.load(session.session_id, user_id="user_1")
    lost.approvals = []
    lost.checkpoints[0]["phase"] = "waiting_approval"
    lost.checkpoints[0]["result"] = pending["result"]
    lost.checkpoints[0]["reviewed"] = False
    store.save(lost)
    empty = ToolTable(cwd=table.cwd)
    missing = run_tool(
        lost,
        empty,
        store,
        tool_call_id="call_done",
        name="run_command",
        argument=EXACT_COMMAND,
        approval_id=approval_id,
    )
    assert missing["stop_reason"] == "resume_needs_review"
    assert empty.executed == []


def test_open_intent_review_does_not_call_the_tool(tmp_path) -> None:
    _workspace, store, session, table = _bind(tmp_path)
    session.begin_intent("call_open", "run_command", {"argument": EXACT_COMMAND})
    store.save(session)
    calls: list[str] = []
    original = table.call

    def spy(name: str, *, argument: str = "", approval_id: str | None = None, tool_call_id: str = "") -> dict[str, object]:
        calls.append(name)
        return original(name, argument=argument, approval_id=approval_id, tool_call_id=tool_call_id)

    table.call = spy  # type: ignore[method-assign]
    stopped = run_tool(session, table, store, tool_call_id="call_next", name="run_command", argument=EXACT_COMMAND)
    assert stopped["stop_reason"] == "resume_needs_review"
    assert calls == []
    reviewed = resolve_review(session, table.broker, store, "call_open", phase="failed", note="unknown effect")
    assert reviewed["executed"] is False
    assert calls == []
    assert table.executed == []
    with pytest.raises(StateError, match="review_not_required"):
        resolve_review(session, table.broker, store, "call_open", phase="completed", note="again")


def test_old_checkpoint_shape_still_loads(tmp_path) -> None:
    _workspace, store, session, _table = _bind(tmp_path)
    session.begin_intent("call_old", "run_command", {"argument": EXACT_COMMAND})
    store.save(session)
    payload = json.loads(store.path_for(session.session_id).read_text(encoding="utf-8"))
    for item in payload["checkpoints"]:
        item.pop("argument_hash")
        item.pop("approval_id")
        item.pop("policy_digest")
        item.pop("reviewed")
    payload.pop("approvals")
    restored = Session.from_dict(payload)
    assert restored.approvals == []
    assert restored.checkpoints[0]["phase"] == "intent"
    assert restored.checkpoints[0]["argument_hash"] == ""
    assert restored.open_intent() is not None


def test_approval_request_cannot_be_marked_completed() -> None:
    session = Session.create("user_1")
    with pytest.raises(StateError, match="checkpoint_not_complete"):
        session.complete_checkpoint(
            "call_record",
            "run_command",
            {"argument": EXACT_COMMAND},
            {"ok": False, "error": "approval_required", "executed": False, "approval_id": "apr_x"},
        )
