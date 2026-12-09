# 这个文件证明 shell 审批挂在同一个 Broker 上：没批准不执行，批准后只执行一次。
# 等待批准可以接着做；执行已经开始但结果没落下时，只能停下来请人看。
# 默认不访问网络。pytest 子进程被换成桩，计数用来证明有没有真的启动。
from __future__ import annotations

import json
from pathlib import Path

import pytest

from coding_agent import CodingAgent, Session, SessionStatus, SessionStore, Workspace
from coding_agent.approval import ApprovalStatus
from coding_agent.shell import _POLICY


def _repo(tmp_path: Path) -> Workspace:
    root = tmp_path / "repo"
    workspace = Workspace(root)
    (root / "README.md").write_text("project readme", encoding="utf-8")
    return workspace


def _tool(arguments: dict[str, object], call_id: str = "call_pytest") -> dict[str, object]:
    return {
        "role": "assistant",
        "content": None,
        "tool_calls": [
            {
                "id": call_id,
                "type": "function",
                "function": {"name": "shell", "arguments": json.dumps(arguments, ensure_ascii=False)},
            }
        ],
    }


class Scripted:
    def __init__(self, replies: list[dict[str, object]]) -> None:
        self.replies = list(replies)
        self.last_meta = None

    def complete(
        self,
        messages: list[dict[str, object]],
        tools: object = None,
        **kwargs: object,
    ) -> dict[str, object]:
        del messages, tools, kwargs
        if not self.replies:
            return {"role": "assistant", "content": "done"}
        return self.replies.pop(0)


def _passed() -> object:
    from coding_agent.testing import TestResult

    return TestResult(
        passed=True,
        exit_code=0,
        stdout="1 passed",
        stderr="",
        duration_ms=3,
        timed_out=False,
        error=None,
    )


def _install_pytest(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    calls: list[str] = []

    def fake_run(*args: object, **kwargs: object) -> object:
        del args, kwargs
        calls.append("pytest")
        return _passed()

    monkeypatch.setattr("coding_agent.shell.run_pytest", fake_run)
    return calls


def _agent(tmp_path: Path, replies: list[dict[str, object]]) -> tuple[CodingAgent, Session, SessionStore]:
    workspace = _repo(tmp_path)
    store = SessionStore(tmp_path / "state", workspace_root=workspace.root)
    session = Session.create("run pytest")
    agent = CodingAgent(workspace, Scripted(replies), store=store)
    return agent, session, store


def test_one_broker_keeps_approval_across_agent_calls(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls = _install_pytest(monkeypatch)
    agent, session, store = _agent(tmp_path, [_tool({"command": "pytest"}), {"role": "assistant", "content": "done"}])
    broker = agent.broker
    waiting = agent.run("run pytest", session)
    assert agent.broker is broker
    assert waiting.approval_id is not None
    assert broker.get(waiting.approval_id).status is ApprovalStatus.PENDING
    continued = agent.run("run pytest", store.load(session.session_id))
    assert agent.broker is broker
    assert broker.get(waiting.approval_id).status is ApprovalStatus.PENDING
    assert continued.stop_reason == "completed"
    assert calls == []


def test_approval_required_returns_id_and_does_not_run(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls = _install_pytest(monkeypatch)
    agent, session, store = _agent(tmp_path, [_tool({"command": "pytest"})])
    result = agent.run("run pytest", session)
    saved = store.load(session.session_id)
    checkpoint = saved.checkpoint_for("call_pytest")
    assert result.stop_reason == "approval_required"
    assert result.content == "approval_required"
    assert result.approval_id
    assert checkpoint is not None
    assert checkpoint["phase"] == "waiting_approval"
    assert checkpoint["approval_id"] == result.approval_id
    assert saved.status is SessionStatus.PAUSED
    assert saved.completed_result("call_pytest") is None
    assert calls == []


def test_approved_call_continues_once_with_the_same_ids(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls = _install_pytest(monkeypatch)
    agent, session, store = _agent(tmp_path, [_tool({"command": "pytest"})])
    waiting = agent.run("run pytest", session)
    approval_id = str(waiting.approval_id)
    agent.broker.approve(approval_id)
    done = agent.continue_approval(
        store.load(session.session_id),
        tool_call_id="call_pytest",
        approval_id=approval_id,
    )
    assert done.stop_reason == "completed"
    assert calls == ["pytest"]
    saved = store.load(session.session_id)
    assert saved.checkpoint_for("call_pytest")["phase"] == "completed"
    assert agent.broker.get(approval_id).status is ApprovalStatus.EXECUTED
    again = agent.continue_approval(
        saved,
        tool_call_id="call_pytest",
        approval_id=approval_id,
    )
    assert again.stop_reason == "denied"
    assert again.content == "approval_closed"
    assert calls == ["pytest"]


def test_model_retry_uses_the_original_tool_call_and_approval(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls = _install_pytest(monkeypatch)
    agent, session, store = _agent(tmp_path, [_tool({"command": "pytest"})])
    waiting = agent.run("run pytest", session)
    approval_id = str(waiting.approval_id)
    agent.broker.approve(approval_id)
    agent.llm.replies.append(_tool({"command": "pytest", "approval_id": approval_id}))
    agent.llm.replies.append({"role": "assistant", "content": "done"})
    done = agent.run("run pytest", store.load(session.session_id))
    assert done.stop_reason == "completed"
    assert calls == ["pytest"]


def test_reject_invalid_and_consumed_approvals_do_not_run(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls = _install_pytest(monkeypatch)
    agent, session, store = _agent(tmp_path, [_tool({"command": "pytest"})])
    waiting = agent.run("run pytest", session)
    approval_id = str(waiting.approval_id)
    missing = agent.continue_approval(
        store.load(session.session_id),
        tool_call_id="call_pytest",
        approval_id="apr_missing",
    )
    assert missing.content == "unknown_approval"
    agent.broker.reject(approval_id)
    rejected = agent.continue_approval(
        store.load(session.session_id),
        tool_call_id="call_pytest",
        approval_id=approval_id,
    )
    assert rejected.content == "approval_rejected"
    assert agent.broker.get(approval_id).status is ApprovalStatus.USER_REJECTED
    assert calls == []
    consumed = agent.continue_approval(
        store.load(session.session_id),
        tool_call_id="call_pytest",
        approval_id=approval_id,
    )
    assert consumed.content == "approval_closed"
    assert calls == []


def test_tampered_command_cannot_reuse_approval(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls = _install_pytest(monkeypatch)
    agent, session, store = _agent(tmp_path, [_tool({"command": "pytest"})])
    waiting = agent.run("run pytest", session)
    approval_id = str(waiting.approval_id)
    agent.broker.approve(approval_id)
    denied = agent.continue_approval(
        store.load(session.session_id),
        tool_call_id="call_pytest",
        approval_id=approval_id,
        command="pytest -q",
    )
    assert denied.content == "approval_mismatch"
    assert agent.broker.get(approval_id).status is ApprovalStatus.DENIED
    assert calls == []


def test_cwd_or_policy_change_is_revalidated(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls = _install_pytest(monkeypatch)
    agent, session, store = _agent(tmp_path, [_tool({"command": "pytest"})])
    waiting = agent.run("run pytest", session)
    approval_id = str(waiting.approval_id)
    agent.broker.approve(approval_id)
    agent.workspace = Workspace(tmp_path / "other")
    moved = agent.continue_approval(
        store.load(session.session_id),
        tool_call_id="call_pytest",
        approval_id=approval_id,
    )
    assert moved.content == "approval_mismatch"
    assert calls == []

    agent, session, store = _agent(tmp_path / "policy", [_tool({"command": "pytest"})])
    calls.clear()
    waiting = agent.run("run pytest", session)
    approval_id = str(waiting.approval_id)
    agent.broker.approve(approval_id)
    monkeypatch.setattr("coding_agent.shell._POLICY", _POLICY + "|changed")
    changed = agent.continue_approval(
        store.load(session.session_id),
        tool_call_id="call_pytest",
        approval_id=approval_id,
    )
    assert changed.content == "approval_mismatch"
    assert calls == []


def test_saved_approval_reloads_and_unsaved_approval_does_not_run(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls = _install_pytest(monkeypatch)
    agent, session, store = _agent(tmp_path, [_tool({"command": "pytest"})])
    waiting = agent.run("run pytest", session)
    approval_id = str(waiting.approval_id)
    agent.broker.approve(approval_id)
    forgotten = CodingAgent(_repo(tmp_path), Scripted([]), store=store)
    held = forgotten.continue_approval(
        store.load(session.session_id),
        tool_call_id="call_pytest",
        approval_id=approval_id,
    )
    assert held.stop_reason == "approval_required"
    assert held.content == "approval_required"
    assert calls == []

    agent.save_approvals(store.load(session.session_id))
    restored = CodingAgent(_repo(tmp_path), Scripted([]), store=store)
    done = restored.continue_approval(
        store.load(session.session_id),
        tool_call_id="call_pytest",
        approval_id=approval_id,
    )
    assert done.stop_reason == "completed"
    assert restored.broker.get(approval_id).status is ApprovalStatus.EXECUTED
    assert calls == ["pytest"]


def test_interrupted_execution_needs_review(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls = _install_pytest(monkeypatch)
    agent, session, store = _agent(tmp_path, [_tool({"command": "pytest"})])
    waiting = agent.run("run pytest", session)
    approval_id = str(waiting.approval_id)
    agent.broker.approve(approval_id)
    agent.save_approvals(store.load(session.session_id))

    def explode(name: str, args: dict[str, object], **kwargs: object) -> dict[str, object]:
        del name, args, kwargs
        raise RuntimeError("killed during shell")

    monkeypatch.setattr("coding_agent.agent.execute_tool", explode)
    with pytest.raises(RuntimeError, match="killed during shell"):
        agent.continue_approval(
            store.load(session.session_id),
            tool_call_id="call_pytest",
            approval_id=approval_id,
        )
    saved = store.load(session.session_id)
    assert saved.checkpoint_for("call_pytest")["phase"] == "executing"
    fresh = CodingAgent(_repo(tmp_path), Scripted([]), store=store)
    review = fresh.run(saved.state.goal, saved)
    assert review.stop_reason == "resume_needs_review"
    assert calls == []


def test_preapproved_pytest_still_runs_and_dangerous_seed_does_not(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls = _install_pytest(monkeypatch)
    workspace = _repo(tmp_path)
    store = SessionStore(tmp_path / "state", workspace_root=workspace.root)
    allowed = CodingAgent(
        workspace,
        Scripted([_tool({"command": "pytest"}), {"role": "assistant", "content": "done"}]),
        approved_commands={"pytest"},
        store=store,
    )
    done = allowed.run("run pytest", Session.create("run pytest"))
    assert done.stop_reason == "completed"
    assert calls == ["pytest"]

    blocked = CodingAgent(
        workspace,
        Scripted([_tool({"command": "rm -rf ."}, "call_rm")]),
        approved_commands={"rm -rf ."},
        store=store,
    )
    denied = blocked.run("delete", Session.create("delete"))
    assert denied.stop_reason == "denied"
    assert denied.content == "dangerous_command"
    assert blocked.executed_shell == []
    assert calls == ["pytest"]
