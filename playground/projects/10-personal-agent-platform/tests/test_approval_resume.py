# 批准暂停以后，只能用原来的 tool_call_id 和 approval_id 继续。
# 宿主负责 approve() 和 save_approvals()。循环不授权，也不改写原始命令。
# run_command 仍不启动进程。executed 里的 record ok 不是沙箱，也不是恰好一次。

from __future__ import annotations

import json

import pytest

from agent_platform.checkpoint import save_approvals
from agent_platform.llm import FakeLLM, final_message, tool_message
from agent_platform.loop import AgentLoop
from agent_platform.session import Session, SessionStore
from agent_platform.tools import EXACT_COMMAND, POLICY_VERSION, ToolTable


def _loop(tmp_path, provider, **kwargs):
    workspace = tmp_path / "workspace"
    workspace.mkdir(parents=True, exist_ok=True)
    store = SessionStore(tmp_path / "sessions", workspace_root=workspace)
    table = ToolTable(cwd=str(workspace))
    loop = AgentLoop(provider=provider, table=table, store=store, **kwargs)
    return loop, Session.create("user_1"), table


def _paused(tmp_path, **kwargs):
    provider = FakeLLM(
        [
            tool_message("call_cmd", "run_command", EXACT_COMMAND),
            final_message("已记下。"),
        ]
    )
    loop, session, table = _loop(tmp_path, provider, **kwargs)
    result = loop.run(session, "记下一条")
    return loop, session, table, provider, result


def _host_approve(loop, session, approval_id: str) -> None:
    loop.table.broker.approve(approval_id)
    save_approvals(session, loop.table.broker, loop.store)


def _user_turns(session) -> list[str]:
    return [turn.text for turn in session.turns if turn.role == "user"]


def _user_text(messages: list[dict[str, str]]) -> str:
    return "\n".join(item["content"] for item in messages if item["role"] == "user")


def test_run_command_pauses_for_approval(tmp_path) -> None:
    loop, session, table, provider, result = _paused(tmp_path)
    assert result.stop_reason == "approval_required"
    assert result.approval_id
    assert result.tool_call_ids == ["call_cmd"]
    assert table.executed == []
    assert session.checkpoint_for("call_cmd")["phase"] == "waiting_approval"
    assert session.runtime.status == "waiting_approval"
    assert session.runtime.goal == "记下一条"
    assert session.runtime.paused_tool_call_id == "call_cmd"
    assert session.runtime.steps_used == 1
    assert _user_turns(session) == ["记下一条"]
    assert len(provider.seen) == 1
    assert provider._script


def test_host_persists_approval_without_running_the_tool(tmp_path) -> None:
    loop, session, table, _provider, result = _paused(tmp_path)
    _host_approve(loop, session, result.approval_id)
    stored = loop.store.load(session.session_id, user_id="user_1")
    assert stored.approvals[0]["status"] == "user_approved"
    assert stored.approvals[0]["command"] == EXACT_COMMAND
    assert stored.checkpoints[0]["phase"] == "waiting_approval"
    assert table.executed == []


def test_continue_uses_the_saved_call_and_then_answers(tmp_path) -> None:
    loop, session, table, provider, result = _paused(tmp_path)
    _host_approve(loop, session, result.approval_id)
    done = loop.continue_approval(session, "call_cmd", result.approval_id)
    assert done.stop_reason == "completed"
    assert done.content == "已记下。"
    assert done.tool_call_ids == ["call_cmd"]
    assert table.executed == [EXACT_COMMAND]
    assert session.checkpoint_for("call_cmd")["phase"] == "completed"
    assert session.runtime.observations[0]["tool_call_id"] == "call_cmd"
    assert session.runtime.observations[0]["argument"] == EXACT_COMMAND
    assert "观察：" + EXACT_COMMAND in _user_text(provider.seen[-1])
    assert _user_text(provider.seen[-1]).count("观察：") == 1
    assert _user_turns(session) == ["记下一条"]


def test_user_reject_does_not_execute(tmp_path) -> None:
    loop, session, table, provider, result = _paused(tmp_path)
    loop.table.broker.reject(result.approval_id)
    save_approvals(session, loop.table.broker, loop.store)
    done = loop.continue_approval(session, "call_cmd", result.approval_id)
    assert done.stop_reason == "rejected"
    assert table.executed == []
    assert session.checkpoint_for("call_cmd")["phase"] == "rejected"
    assert len(provider.seen) == 1


def test_invalid_approval_id_does_not_execute(tmp_path) -> None:
    loop, session, table, provider, result = _paused(tmp_path)
    _host_approve(loop, session, result.approval_id)
    done = loop.continue_approval(session, "call_cmd", "apr_invalid")
    assert done.stop_reason == "denied"
    assert table.executed == []
    assert session.checkpoint_for("call_cmd")["phase"] == "waiting_approval"
    assert len(provider.seen) == 1


def test_consumed_approval_is_not_executed_again(tmp_path) -> None:
    loop, session, table, provider, result = _paused(tmp_path)
    _host_approve(loop, session, result.approval_id)
    done = loop.continue_approval(session, "call_cmd", result.approval_id)
    assert done.stop_reason == "completed"
    seen = len(provider.seen)
    again = loop.continue_approval(session, "call_cmd", result.approval_id)
    assert again.stop_reason == "denied"
    assert again.error == "approval_closed"
    assert table.executed == [EXACT_COMMAND]
    assert len(provider.seen) == seen


def test_tampered_command_does_not_execute(tmp_path) -> None:
    loop, session, table, _provider, result = _paused(tmp_path)
    _host_approve(loop, session, result.approval_id)
    stored = loop.store.load(session.session_id, user_id="user_1")
    stored.approvals[0]["command"] = EXACT_COMMAND + " ; rm"
    loop.store.save(stored)
    fresh = AgentLoop(
        provider=FakeLLM([final_message("不应执行")]),
        table=ToolTable(cwd=str(loop.table.cwd)),
        store=loop.store,
    )
    loaded = loop.store.load(session.session_id, user_id="user_1")
    done = fresh.continue_approval(loaded, "call_cmd", result.approval_id)
    assert done.stop_reason == "resume_needs_review"
    assert fresh.table.executed == []
    assert table.executed == []
    assert fresh.provider.seen == []


def test_cwd_change_does_not_execute(tmp_path) -> None:
    loop, session, table, _provider, result = _paused(tmp_path)
    _host_approve(loop, session, result.approval_id)
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    other = ToolTable(cwd=str(elsewhere))
    fresh = AgentLoop(provider=FakeLLM([final_message("不应执行")]), table=other, store=loop.store)
    loaded = loop.store.load(session.session_id, user_id="user_1")
    done = fresh.continue_approval(loaded, "call_cmd", result.approval_id)
    assert done.stop_reason == "denied"
    assert done.error == "approval_mismatch"
    assert other.executed == []
    assert table.executed == []
    assert loaded.checkpoint_for("call_cmd")["phase"] == "waiting_approval"


def test_policy_change_does_not_execute(tmp_path, monkeypatch: pytest.MonkeyPatch) -> None:
    loop, session, table, _provider, result = _paused(tmp_path)
    _host_approve(loop, session, result.approval_id)
    monkeypatch.setattr("agent_platform.tools.POLICY_VERSION", POLICY_VERSION + "|changed")
    done = loop.continue_approval(session, "call_cmd", result.approval_id)
    assert done.stop_reason == "denied"
    assert table.executed == []
    assert session.checkpoint_for("call_cmd")["phase"] == "denied"


def test_reloaded_session_can_continue(tmp_path) -> None:
    loop, session, table, _provider, result = _paused(tmp_path)
    _host_approve(loop, session, result.approval_id)
    raw = json.loads(loop.store.path_for(session.session_id).read_text(encoding="utf-8"))
    assert raw["runtime"]["goal"] == "记下一条"
    assert raw["runtime"]["paused_tool_call_id"] == "call_cmd"
    continuer = FakeLLM([final_message("已记下。")])
    fresh = AgentLoop(provider=continuer, table=ToolTable(cwd=str(loop.table.cwd)), store=loop.store)
    loaded = loop.store.load(session.session_id, user_id="user_1")
    done = fresh.continue_approval(loaded, "call_cmd", result.approval_id)
    assert done.stop_reason == "completed"
    assert done.content == "已记下。"
    assert fresh.table.executed == [EXACT_COMMAND]
    assert table.executed == []
    assert _user_turns(loaded) == ["记下一条"]
    assert _user_text(continuer.seen[-1]).count("观察：") == 1
    assert loaded.runtime.observations[0]["tool_call_id"] == "call_cmd"


def test_unsaved_approval_stays_pending_after_reload(tmp_path) -> None:
    loop, session, table, _provider, result = _paused(tmp_path)
    loop.table.broker.approve(result.approval_id)
    loaded = loop.store.load(session.session_id, user_id="user_1")
    assert loaded.approvals[0]["status"] == "pending"
    fresh = AgentLoop(
        provider=FakeLLM([final_message("不应执行")]),
        table=ToolTable(cwd=str(loop.table.cwd)),
        store=loop.store,
    )
    done = fresh.continue_approval(loaded, "call_cmd", result.approval_id)
    assert done.stop_reason == "approval_required"
    assert done.approval_id == result.approval_id
    assert fresh.table.executed == []
    assert table.executed == []
    assert fresh.provider.seen == []
    assert loaded.checkpoint_for("call_cmd")["phase"] == "waiting_approval"


def test_second_run_does_not_append_the_user_question(tmp_path) -> None:
    loop, session, table, provider, result = _paused(tmp_path)
    again = loop.run(session, "记下一条")
    assert again.stop_reason == "approval_required"
    assert again.approval_id == result.approval_id
    assert again.tool_call_ids == ["call_cmd"]
    assert _user_turns(session) == ["记下一条"]
    assert len(provider.seen) == 1
    assert table.executed == []


def test_different_question_cannot_replace_a_waiting_task(tmp_path) -> None:
    loop, session, _table, provider, result = _paused(tmp_path)
    again = loop.run(session, "改成另一件事")
    assert again.stop_reason == "approval_required"
    assert again.approval_id == result.approval_id
    assert session.runtime.goal == "记下一条"
    assert session.runtime.paused_tool_call_id == "call_cmd"
    assert _user_turns(session) == ["记下一条"]
    assert len(provider.seen) == 1


def test_restored_observation_appears_once(tmp_path) -> None:
    loop, session, _table, provider, result = _paused(tmp_path)
    _host_approve(loop, session, result.approval_id)
    loop.continue_approval(session, "call_cmd", result.approval_id)
    assert len(session.runtime.observations) == 1
    assert _user_text(provider.seen[-1]).count("观察：") == 1
    assert _user_turns(session) == ["记下一条"]


def test_interrupted_execution_needs_review(tmp_path, monkeypatch: pytest.MonkeyPatch) -> None:
    loop, session, table, _provider, result = _paused(tmp_path)
    _host_approve(loop, session, result.approval_id)

    def explode(self, name, argument="", approval_id=None, tool_call_id=""):
        raise RuntimeError("killed")

    monkeypatch.setattr(ToolTable, "call", explode)
    with pytest.raises(RuntimeError, match="killed"):
        loop.continue_approval(session, "call_cmd", result.approval_id)
    assert session.checkpoint_for("call_cmd")["phase"] == "executing"
    assert table.executed == []
    loaded = loop.store.load(session.session_id, user_id="user_1")
    fresh = AgentLoop(
        provider=FakeLLM([final_message("不应自动重跑")]),
        table=ToolTable(cwd=str(loop.table.cwd)),
        store=loop.store,
    )
    review = fresh.run(loaded, "继续")
    assert review.stop_reason == "resume_needs_review"
    assert fresh.provider.seen == []
    assert fresh.table.executed == []
    assert loaded.checkpoint_for("call_cmd")["phase"] == "executing"
    assert _user_turns(loaded) == ["记下一条"]


def test_resume_does_not_call_the_model_when_steps_are_spent(tmp_path) -> None:
    loop, session, _table, provider, result = _paused(tmp_path, max_steps=1)
    _host_approve(loop, session, result.approval_id)
    continuer = FakeLLM([final_message("不应再问模型")])
    fresh = AgentLoop(
        provider=continuer,
        table=ToolTable(cwd=str(loop.table.cwd)),
        store=loop.store,
        max_steps=1,
    )
    loaded = loop.store.load(session.session_id, user_id="user_1")
    done = fresh.continue_approval(loaded, "call_cmd", result.approval_id)
    assert done.stop_reason == "max_steps_exceeded"
    assert done.observations == [EXACT_COMMAND]
    assert continuer.seen == []
    assert len(provider.seen) == 1
    assert fresh.table.executed == [EXACT_COMMAND]
    assert loaded.runtime.observations[0]["tool_call_id"] == "call_cmd"


def test_approval_wait_does_not_consume_active_time(tmp_path) -> None:
    class Clock:
        def __init__(self) -> None:
            self.now = 0.0

        def __call__(self) -> float:
            return self.now

    clock = Clock()
    loop, session, table, _provider, result = _paused(tmp_path, timeout_s=30, clock=clock)
    assert session.runtime.active_seconds < 1
    clock.now = 100.0
    again = loop.run(session, "等了很久")
    assert again.stop_reason == "approval_required"
    assert session.runtime.active_seconds < 1
    _host_approve(loop, session, result.approval_id)
    done = loop.continue_approval(session, "call_cmd", result.approval_id)
    assert done.stop_reason == "completed"
    assert table.executed == [EXACT_COMMAND]
    assert session.runtime.active_seconds < 1


def test_old_session_without_runtime_still_loads(tmp_path) -> None:
    loop, session, _table, _provider, _result = _paused(tmp_path)
    path = loop.store.path_for(session.session_id)
    payload = json.loads(path.read_text(encoding="utf-8"))
    del payload["runtime"]
    path.write_text(json.dumps(payload), encoding="utf-8")
    loaded = loop.store.load(session.session_id, user_id="user_1")
    assert loaded.runtime.status == "idle"
    assert loaded.runtime.goal == ""
    assert loaded.runtime.observations == []
    assert loaded.checkpoint_for("call_cmd")["phase"] == "waiting_approval"
    blocked = loop.run(loaded, "新任务")
    assert blocked.stop_reason == "approval_required"
    assert _user_turns(loaded) == ["记下一条"]
    assert len(_provider.seen) == 1
