# 端到端只补现有测试没有串起来的生命周期。
# 不放宽原断言。run_command 不启动进程，executed 里的记录不是沙箱。

from __future__ import annotations

import pytest

from agent_platform.checkpoint import save_approvals
from agent_platform.context import ContextBuilder
from agent_platform.errors import ProviderError
from agent_platform.llm import FakeLLM, final_message, tool_message
from agent_platform.loop import AgentLoop
from agent_platform.memory import LongTermMemory, WorkingMemory
from agent_platform.session import Session, SessionStore
from agent_platform.tools import EXACT_COMMAND, ToolTable


def _loop(tmp_path, provider, **kwargs):
    workspace = tmp_path / "workspace"
    workspace.mkdir(parents=True, exist_ok=True)
    store = SessionStore(tmp_path / "sessions", workspace_root=workspace)
    table = ToolTable(cwd=str(workspace))
    loop = AgentLoop(provider=provider, table=table, store=store, **kwargs)
    return loop, Session.create("user_1"), table


def _user_turns(session) -> list[str]:
    return [turn.text for turn in session.turns if turn.role == "user"]


def _paused(tmp_path, **kwargs):
    provider = kwargs.pop("provider", None)
    if provider is None:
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


def test_read_note_reload_matches_runtime_and_trace(tmp_path) -> None:
    provider = FakeLLM(
        [
            tool_message("call_note", "read_note", "n1"),
            final_message("最近几轮会留在窗口里。"),
        ]
    )
    loop, session, table = _loop(tmp_path, provider)
    result = loop.run(session, "请读窗口笔记")
    loaded = loop.store.load(session.session_id, user_id="user_1")
    linked = [item for item in loaded.trace if item.get("tool_call_id") == "call_note"]
    assert result.stop_reason == "completed"
    assert result.content == "最近几轮会留在窗口里。"
    assert table.executed == []
    assert loaded.runtime.status == "completed"
    assert loaded.runtime.observations == [
        {
            "tool_call_id": "call_note",
            "name": "read_note",
            "argument": "n1",
            "text": "窗口只保留最近几轮。",
        }
    ]
    assert [turn.role for turn in loaded.turns] == ["user", "assistant"]
    assert loaded.turns[1].text == result.content
    assert {item["type"] for item in linked} >= {"llm", "observation"}
    assert "窗口只保留最近几轮。" in provider.seen[1][1]["content"]


def test_reloaded_completion_keeps_one_observation_and_trace(tmp_path) -> None:
    loop, session, table, _provider, result = _paused(tmp_path)
    _host_approve(loop, session, result.approval_id)
    done = loop.continue_approval(session, "call_cmd", result.approval_id)
    loaded = loop.store.load(session.session_id, user_id="user_1")
    linked = [item for item in loaded.trace if item.get("tool_call_id") == "call_cmd"]
    context = ContextBuilder().build(
        session=loaded,
        working=WorkingMemory(goal=loaded.runtime.goal),
        long_term=LongTermMemory(),
        knowledge=[],
        question=loaded.runtime.goal,
        observations=list(loaded.runtime.observations),
    )
    prompt = context[1]["content"]
    assert done.stop_reason == "completed"
    assert table.executed == [EXACT_COMMAND]
    assert loaded.checkpoints[0]["phase"] == "completed"
    assert loaded.approvals[0]["status"] == "executed"
    assert loaded.approvals[0]["tool_call_id"] == "call_cmd"
    assert loaded.runtime.status == "completed"
    assert len(loaded.runtime.observations) == 1
    assert loaded.runtime.observations[0]["tool_call_id"] == "call_cmd"
    assert _user_turns(loaded) == ["记下一条"]
    assert [turn.role for turn in loaded.turns] == ["user", "assistant"]
    assert prompt.count("观察：") == 1
    assert {item["type"] for item in linked} >= {"llm", "observation"}


def test_wrong_tool_call_id_does_not_execute(tmp_path) -> None:
    loop, session, table, provider, result = _paused(tmp_path)
    _host_approve(loop, session, result.approval_id)
    done = loop.continue_approval(session, "call_other", result.approval_id)
    assert done.stop_reason == "denied"
    assert table.executed == []
    assert session.checkpoint_for("call_cmd")["phase"] == "waiting_approval"
    assert len(provider.seen) == 1


def test_argument_hash_mismatch_does_not_execute(tmp_path) -> None:
    loop, session, table, _provider, result = _paused(tmp_path)
    _host_approve(loop, session, result.approval_id)
    stored = loop.store.load(session.session_id, user_id="user_1")
    stored.checkpoints[0]["argument_hash"] = "f" * 64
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
    assert loaded.checkpoint_for("call_cmd")["phase"] == "resume_needs_review"


def test_executing_side_effect_is_not_rerun(tmp_path, monkeypatch: pytest.MonkeyPatch) -> None:
    loop, session, table, _provider, result = _paused(tmp_path)
    _host_approve(loop, session, result.approval_id)
    original = ToolTable.call

    def explode(self, name, argument="", approval_id=None, tool_call_id=""):
        if approval_id:
            self.executed.append(argument)
            raise RuntimeError("killed after effect")
        return original(self, name, argument=argument, approval_id=approval_id, tool_call_id=tool_call_id)

    monkeypatch.setattr(ToolTable, "call", explode)
    with pytest.raises(RuntimeError, match="killed after effect"):
        loop.continue_approval(session, "call_cmd", result.approval_id)
    assert table.executed == [EXACT_COMMAND]
    assert session.checkpoint_for("call_cmd")["phase"] == "executing"
    loaded = loop.store.load(session.session_id, user_id="user_1")
    fresh_table = ToolTable(cwd=str(loop.table.cwd))
    fresh = AgentLoop(
        provider=FakeLLM([final_message("不应自动重跑"), tool_message("call_cmd", "run_command", EXACT_COMMAND)]),
        table=fresh_table,
        store=loop.store,
    )
    review = fresh.run(loaded, "继续")
    assert review.stop_reason == "resume_needs_review"
    assert fresh.provider.seen == []
    assert fresh_table.executed == []
    assert table.executed == [EXACT_COMMAND]
    again = fresh.continue_approval(loaded, "call_cmd", result.approval_id)
    assert again.stop_reason == "resume_needs_review"
    assert fresh_table.executed == []
    assert loaded.checkpoint_for("call_cmd")["phase"] == "executing"


def test_provider_failure_after_success_does_not_rerun_the_tool(tmp_path) -> None:
    provider = FakeLLM([tool_message("call_cmd", "run_command", EXACT_COMMAND)])
    loop, session, table, _provider, result = _paused(tmp_path, provider=provider)
    _host_approve(loop, session, result.approval_id)
    with pytest.raises(ProviderError, match="script_exhausted"):
        loop.continue_approval(session, "call_cmd", result.approval_id)
    assert table.executed == [EXACT_COMMAND]
    assert session.checkpoint_for("call_cmd")["phase"] == "completed"
    assert session.runtime.status == "stopped"
    assert session.runtime.observations[0]["tool_call_id"] == "call_cmd"
    assert [turn.role for turn in session.turns] == ["user"]
    loaded = loop.store.load(session.session_id, user_id="user_1")
    assert loaded.checkpoints[0]["phase"] == "completed"
    assert loaded.approvals[0]["status"] == "executed"
    assert loaded.runtime.observations[0]["tool_call_id"] == "call_cmd"
    fresh_table = ToolTable(cwd=str(loop.table.cwd))
    blocked = AgentLoop(
        provider=FakeLLM([final_message("不应再执行")]),
        table=fresh_table,
        store=loop.store,
    )
    closed = blocked.continue_approval(loaded, "call_cmd", result.approval_id)
    assert closed.stop_reason == "denied"
    assert closed.error == "approval_closed"
    assert fresh_table.executed == []
    replay_table = ToolTable(cwd=str(loop.table.cwd))
    replay = AgentLoop(
        provider=FakeLLM(
            [
                tool_message("call_cmd", "run_command", EXACT_COMMAND),
                final_message("这是新任务。"),
            ]
        ),
        table=replay_table,
        store=loop.store,
    )
    again = replay.run(loaded, "另一问")
    assert again.stop_reason == "completed"
    assert again.content == "这是新任务。"
    assert replay_table.executed == []
    assert table.executed == [EXACT_COMMAND]
    assert loaded.checkpoint_for("call_cmd")["phase"] == "completed"
    assert _user_turns(loaded) == ["记下一条", "另一问"]


def test_resume_stops_when_tool_budget_is_spent(tmp_path) -> None:
    loop, session, table, provider, result = _paused(tmp_path, max_tool_calls=1)
    _host_approve(loop, session, result.approval_id)
    done = loop.continue_approval(session, "call_cmd", result.approval_id)
    assert done.stop_reason == "max_tool_calls_exceeded"
    assert table.executed == []
    assert session.checkpoint_for("call_cmd")["phase"] == "waiting_approval"
    assert len(provider.seen) == 1
    assert provider._script


def test_resume_stops_when_saved_active_time_is_spent(tmp_path) -> None:
    loop, session, table, provider, result = _paused(tmp_path, timeout_s=30)
    _host_approve(loop, session, result.approval_id)
    session.runtime.active_seconds = 30
    done = loop.continue_approval(session, "call_cmd", result.approval_id)
    assert done.stop_reason == "timeout"
    assert table.executed == []
    assert session.checkpoint_for("call_cmd")["phase"] == "waiting_approval"
    assert len(provider.seen) == 1


def test_resume_truncates_observation_and_final_answer(tmp_path) -> None:
    provider = FakeLLM(
        [
            tool_message("call_cmd", "run_command", EXACT_COMMAND),
            final_message("已经完整记下来了。"),
        ]
    )
    loop, session, table, provider, result = _paused(tmp_path, provider=provider, max_output_chars=4)
    _host_approve(loop, session, result.approval_id)
    done = loop.continue_approval(session, "call_cmd", result.approval_id)
    assert done.stop_reason == "completed"
    assert table.executed == [EXACT_COMMAND]
    assert done.observations[0].endswith("\n...[truncated]")
    assert len(done.observations[0].split("\n...[truncated]")[0]) == 4
    assert done.content.endswith("\n...[truncated]")
    assert len(done.content.split("\n...[truncated]")[0]) == 4
    assert "\n...[truncated]" in provider.seen[-1][1]["content"]
