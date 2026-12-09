# 证明最小循环能读笔记并回答，预算用尽就停，run_command 不会写进 executed。
# FakeLLM 只按脚本回答。测试不访问网络，也不批准命令。
# run_command 仍不启动进程。executed 里即使出现 record ok，也不是沙箱。

from __future__ import annotations

import pytest

from agent_platform.errors import ProviderError
from agent_platform.llm import AssistantMessage, FakeLLM, ToolCall, final_message, tool_message
from agent_platform.loop import AgentLoop
from agent_platform.memory import KnowledgeNote, LongTermMemory
from agent_platform.session import Session, SessionStore
from agent_platform.tools import ToolTable


def _loop(tmp_path, provider, **kwargs):
    workspace = tmp_path / "workspace"
    workspace.mkdir(parents=True)
    store = SessionStore(tmp_path / "sessions", workspace_root=workspace)
    table = ToolTable(cwd=str(workspace))
    loop = AgentLoop(provider=provider, table=table, store=store, **kwargs)
    return loop, Session.create("user_1"), table


def _user_text(messages: list[dict[str, str]]) -> str:
    return "\n".join(item["content"] for item in messages if item["role"] == "user")


class _Clock:
    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        return self.now


def test_read_note_returns_a_final_answer(tmp_path, monkeypatch) -> None:
    calls = {"prompt": 0, "memory": 0}
    from agent_platform.context import assemble_memory as real_memory
    from agent_platform.session import Session as SessionType

    real_prompt = SessionType.prompt

    def prompt(self, **kwargs):
        calls["prompt"] += 1
        return real_prompt(self, **kwargs)

    def memory(**kwargs):
        calls["memory"] += 1
        return real_memory(**kwargs)

    monkeypatch.setattr(SessionType, "prompt", prompt)
    monkeypatch.setattr("agent_platform.context.assemble_memory", memory)
    note = KnowledgeNote(id="k1", key="窗口", text="摘录不能变成事实 RAG-ONLY")
    long_term = LongTermMemory()
    provider = FakeLLM(
        [
            tool_message("call_note", "read_note", "n1"),
            final_message("最近几轮会留在窗口里。"),
        ]
    )
    loop, session, table = _loop(
        tmp_path,
        provider,
        long_term=long_term,
        knowledge=[note],
        history_window=2,
    )
    session.add_turn("user", "更早的口令 ALPHA-EARLY")
    session.add_turn("assistant", "已略过。")
    session.add_turn("user", "中间一轮 ALSO-OLD")
    session.add_turn("assistant", "继续略过。")
    result = loop.run(session, "请读窗口笔记")
    assert result.stop_reason == "completed"
    assert result.content == "最近几轮会留在窗口里。"
    assert result.tool_call_ids == ["call_note"]
    assert table.executed == []
    assert calls["prompt"] >= 1
    assert calls["memory"] >= 1
    assert "ALPHA-EARLY" not in _user_text(provider.seen[0])
    assert "摘录不能变成事实 RAG-ONLY" in _user_text(provider.seen[0])
    assert long_term.retrieve("user_1") == []
    assert "窗口只保留最近几轮。" in _user_text(provider.seen[1])


def test_two_notes_are_read_before_the_final_answer(tmp_path) -> None:
    provider = FakeLLM(
        [
            tool_message("call_n1", "read_note", "n1"),
            tool_message("call_n2", "read_note", "n2"),
            final_message("两则笔记都已读过。"),
        ]
    )
    loop, session, table = _loop(tmp_path, provider)
    result = loop.run(session, "比较两则笔记")
    assert result.stop_reason == "completed"
    assert result.content == "两则笔记都已读过。"
    assert result.tool_call_ids == ["call_n1", "call_n2"]
    assert result.observations == ["窗口只保留最近几轮。", "长期记忆和知识库是两个桶。"]
    assert "窗口只保留最近几轮。" in _user_text(provider.seen[2])
    assert "长期记忆和知识库是两个桶。" in _user_text(provider.seen[2])
    assert table.executed == []


def test_unknown_tool_fails_without_execution(tmp_path, monkeypatch) -> None:
    seen: list[str] = []
    from agent_platform.checkpoint import run_tool as real_run_tool

    def spy(*args, **kwargs):
        seen.append(str(kwargs.get("name")))
        return real_run_tool(*args, **kwargs)

    monkeypatch.setattr("agent_platform.router.run_tool", spy)
    provider = FakeLLM([tool_message("call_web", "search_web", "query")])
    loop, session, table = _loop(tmp_path, provider)
    result = loop.run(session, "搜索一下")
    assert result.stop_reason == "failed"
    assert result.error == "unknown_tool"
    assert seen == ["search_web"]
    assert table.executed == []
    assert len(provider.seen) == 1


def test_illegal_tool_call_fails_without_execution(tmp_path, monkeypatch) -> None:
    def fail_if_called(*args, **kwargs):
        raise AssertionError("illegal call reached run_tool")

    monkeypatch.setattr("agent_platform.router.run_tool", fail_if_called)

    class BadCall:
        def complete(self, messages):
            del messages
            return AssistantMessage(
                kind="tool_call",
                tool_call=ToolCall(tool_call_id="bad id", name="read_note", argument="n1"),
            )

    loop, session, table = _loop(tmp_path, BadCall())
    result = loop.run(session, "读笔记")
    assert result.stop_reason == "failed"
    assert result.error == "illegal_tool_call"
    assert table.executed == []
    with pytest.raises(ProviderError, match="script_exhausted"):
        FakeLLM([]).complete([{"role": "user", "content": "hi"}])
    with pytest.raises(ProviderError, match="invalid_tool_call"):
        FakeLLM([tool_message("bad id", "read_note", "n1")]).complete(
            [{"role": "user", "content": "hi"}]
        )


def test_run_command_stops_before_execution(tmp_path) -> None:
    provider = FakeLLM([tool_message("call_cmd", "run_command", "record ok"), final_message("不应到达")])
    loop, session, table = _loop(tmp_path, provider)
    result = loop.run(session, "记下一条")
    assert result.stop_reason == "approval_required"
    assert result.error == "approval_required"
    assert result.approval_id
    assert table.executed == []
    assert session.checkpoint_for("call_cmd")["phase"] == "waiting_approval"
    assert len(provider.seen) == 1
    assert provider._script


def test_max_steps_stops_before_another_model_call(tmp_path, monkeypatch) -> None:
    provider = FakeLLM(
        [
            tool_message("call_note", "read_note", "n1"),
            final_message("不应再问模型"),
        ]
    )
    loop, session, table = _loop(tmp_path, provider, max_steps=1)
    result = loop.run(session, "读笔记")
    assert result.stop_reason == "max_steps_exceeded"
    assert result.content == ""
    assert result.observations == ["窗口只保留最近几轮。"]
    assert result.tool_call_ids == ["call_note"]
    assert len(provider.seen) == 1
    assert provider._script
    assert table.executed == []

    answered = FakeLLM([final_message("预算内的最终回答")])
    loop, session, table = _loop(tmp_path / "final", answered, max_steps=1)
    done = loop.run(session, "直接回答")
    assert done.stop_reason == "completed"
    assert done.content == "预算内的最终回答"

    dispatched: list[str] = []
    from agent_platform.checkpoint import run_tool as real_run_tool

    def spy(*args, **kwargs):
        dispatched.append(str(kwargs.get("name")))
        return real_run_tool(*args, **kwargs)

    monkeypatch.setattr("agent_platform.router.run_tool", spy)
    blocked = FakeLLM([tool_message("call_blocked", "read_note", "n1")])
    loop, session, table = _loop(tmp_path / "tools", blocked, max_steps=1, max_tool_calls=0)
    limited = loop.run(session, "不给工具次数")
    assert limited.stop_reason == "max_tool_calls_exceeded"
    assert dispatched == []
    assert table.executed == []

    # 结束时会再读一次时钟。最后一个读数停在同一时刻，超时仍发生在工具调用之前。
    clock = iter([0.0, 0.0, 10.0, 10.0])
    late = FakeLLM([tool_message("call_late", "read_note", "n1")])
    loop, session, table = _loop(
        tmp_path / "time",
        late,
        max_steps=1,
        timeout_s=1,
        clock=lambda: next(clock),
    )
    timed = loop.run(session, "补全后超时")
    assert timed.stop_reason == "timeout"
    assert timed.tool_call_ids == []
    assert table.executed == []


def test_max_tool_calls_stops_before_another_tool(tmp_path, monkeypatch) -> None:
    seen: list[str] = []
    from agent_platform.checkpoint import run_tool as real_run_tool

    def spy(*args, **kwargs):
        seen.append(str(kwargs.get("tool_call_id")))
        return real_run_tool(*args, **kwargs)

    monkeypatch.setattr("agent_platform.router.run_tool", spy)
    provider = FakeLLM(
        [
            tool_message("call_n1", "read_note", "n1"),
            tool_message("call_n2", "read_note", "n2"),
            final_message("不应执行第二个工具"),
        ]
    )
    loop, session, table = _loop(tmp_path, provider, max_tool_calls=1, max_steps=4)
    result = loop.run(session, "读两则")
    assert result.stop_reason == "max_tool_calls_exceeded"
    assert seen == ["call_n1"]
    assert len(provider.seen) == 2
    assert table.executed == []


def test_timeout_is_checked_before_the_next_call(tmp_path) -> None:
    before = iter([0.0, 10.0, 10.0])
    provider = FakeLLM([final_message("来不及")])
    loop, session, table = _loop(tmp_path, provider, timeout_s=1, clock=lambda: next(before))
    stopped = loop.run(session, "现在就超时")
    assert stopped.stop_reason == "timeout"
    assert provider.seen == []
    assert table.executed == []

    between = iter([0.0, 0.0, 0.0, 10.0, 10.0])
    again = FakeLLM(
        [
            tool_message("call_note", "read_note", "n1"),
            final_message("第二轮不应发生"),
        ]
    )
    loop, session, table = _loop(tmp_path / "later", again, timeout_s=1, clock=lambda: next(between))
    paused = loop.run(session, "读完再超时")
    assert paused.stop_reason == "timeout"
    assert len(again.seen) == 1
    assert table.executed == []


def test_final_answer_time_is_added_to_active_seconds(tmp_path) -> None:
    clock = _Clock()

    class SlowFinal:
        def complete(self, messages: list[dict[str, str]]) -> AssistantMessage:
            clock.now = 8.0
            return final_message("好")

    loop, session, table = _loop(tmp_path, SlowFinal(), timeout_s=30, clock=clock)
    result = loop.run(session, "直接回答")
    assert result.stop_reason == "completed"
    assert result.content == "好"
    assert session.runtime.active_seconds == 8.0
    assert table.executed == []


def test_provider_error_time_is_added_to_active_seconds(tmp_path) -> None:
    clock = _Clock()

    class SlowFail:
        def complete(self, messages: list[dict[str, str]]) -> AssistantMessage:
            clock.now = 5.0
            raise ProviderError("script_exhausted")

    loop, session, table = _loop(tmp_path, SlowFail(), timeout_s=30, clock=clock)
    with pytest.raises(ProviderError, match="script_exhausted"):
        loop.run(session, "补全失败")
    assert session.runtime.active_seconds == 5.0
    assert session.runtime.status == "stopped"
    assert table.executed == []


def test_long_observation_is_marked_truncated(tmp_path) -> None:
    provider = FakeLLM(
        [
            tool_message("call_note", "read_note", "n1"),
            final_message("好"),
        ]
    )
    loop, session, _table = _loop(tmp_path, provider, max_output_chars=4)
    result = loop.run(session, "读笔记")
    assert result.stop_reason == "completed"
    assert result.observations[0].endswith("\n...[truncated]")
    assert len(result.observations[0].split("\n...[truncated]")[0]) == 4
    assert "\n...[truncated]" in _user_text(provider.seen[1])


def test_long_final_answer_is_marked_truncated(tmp_path) -> None:
    provider = FakeLLM([final_message("这是一段明显超过限制的最终回答")])
    loop, session, _table = _loop(tmp_path, provider, max_output_chars=5)
    result = loop.run(session, "直接回答")
    assert result.stop_reason == "completed"
    assert result.content.endswith("\n...[truncated]")
    assert result.content.startswith("这是一段明")
    assert len(result.content.split("\n...[truncated]")[0]) == 5


def test_trace_links_model_tool_and_observation(tmp_path) -> None:
    provider = FakeLLM(
        [
            tool_message("call_note", "read_note", "n1"),
            final_message("已读。"),
        ]
    )
    loop, session, _table = _loop(tmp_path, provider)
    result = loop.run(session, "读笔记")
    linked = [item for item in session.trace if item.get("tool_call_id") == "call_note"]
    kinds = {item["type"] for item in linked}
    assert result.trace_id == session.trace_id
    assert {"llm", "observation"} <= kinds
    assert any(item["type"] == "tool" and item["name"] == "read_note" for item in session.trace)
    assert all(item["trace_id"] == result.trace_id for item in linked)


def test_open_intent_does_not_call_the_model(tmp_path) -> None:
    provider = FakeLLM([final_message("不应询问模型")])
    loop, session, table = _loop(tmp_path, provider)
    session.begin_intent("call_open", "run_command", {"argument": "record ok"})
    result = loop.run(session, "继续")
    assert result.stop_reason == "resume_needs_review"
    assert provider.seen == []
    assert table.executed == []
    assert session.checkpoint_for("call_open")["phase"] == "intent"
