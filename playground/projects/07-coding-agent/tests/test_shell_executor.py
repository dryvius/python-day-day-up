# 这个文件证明 shell 批准是一次性的：拒绝不能改口，命令或策略变了要重新批。
# 批准记录不能重复执行。用过、失败或被拒绝之后就关闭。
# 名单外的命令即使放进批准集合，也不能启动子进程。
# 默认不访问网络。真正跑起来的只有本机 pytest，那个子进程不是沙箱。
from __future__ import annotations

import sys
from pathlib import Path

import pytest

from coding_agent import Workspace
from coding_agent.approval import ApprovalBroker, ApprovalStatus
from coding_agent.errors import StateError
from coding_agent.shell import execute_shell, policy_digest


def _repo(tmp_path: Path, source: str | None = None) -> Workspace:
    root = tmp_path / "repo"
    workspace = Workspace(root)
    tests = root / "tests"
    tests.mkdir()
    if source is not None:
        (tests / "test_sample.py").write_text(source, encoding="utf-8")
    return workspace


# 防止同一条命令共用一个批准号，或用户拒绝后还能改成批准并执行。
def test_broker_rejects_are_terminal_and_ids_are_unique(tmp_path: Path) -> None:
    workspace = _repo(tmp_path)
    broker = ApprovalBroker()
    cwd = str(workspace.root)
    first = broker.request("pytest", cwd=cwd, policy_digest=policy_digest())
    second = broker.request("pytest", cwd=cwd, policy_digest=policy_digest())
    assert first.approval_id != second.approval_id
    rejected = broker.reject(first.approval_id)
    assert rejected.status == ApprovalStatus.USER_REJECTED
    with pytest.raises(StateError):
        broker.approve(first.approval_id)
    denied = execute_shell(
        "pytest",
        workspace=workspace,
        broker=broker,
        approval_id=first.approval_id,
    )
    assert denied["error"] == "approval_rejected"
    assert denied["ok"] is False


# 防止拿 pytest 的批准去跑 pytest -q，或策略摘要变了仍沿用旧批准。
# 对不上时不能调用真正的测试运行函数。
def test_changed_command_and_policy_need_a_new_approval(tmp_path: Path, monkeypatch: object) -> None:
    workspace = _repo(tmp_path)
    broker = ApprovalBroker()
    calls: list[str] = []

    def fail_if_called(*args: object, **kwargs: object) -> object:
        from coding_agent.testing import TestResult

        calls.append("run")
        return TestResult(True, 0, "1 passed", "", 1, False, None)

    monkeypatch.setattr("coding_agent.shell.run_pytest", fail_if_called)  # type: ignore[attr-defined]
    cwd = str(workspace.root)
    approved = broker.request("pytest", cwd=cwd, policy_digest=policy_digest())
    broker.approve(approved.approval_id)
    changed = execute_shell(
        "pytest -q",
        workspace=workspace,
        broker=broker,
        approval_id=approved.approval_id,
    )
    assert changed["error"] == "approval_mismatch"
    assert calls == []
    mismatch = broker.revalidate(
        broker.request("pytest", cwd=cwd, policy_digest="old").approval_id,
        command="pytest",
        cwd=cwd,
        policy_digest="new",
    )
    assert mismatch == "approval_required"
    pending = broker.request("pytest", cwd=cwd, policy_digest="old")
    broker.approve(pending.approval_id)
    assert (
        broker.revalidate(
            pending.approval_id,
            command="pytest",
            cwd=cwd,
            policy_digest="new",
        )
        == "approval_mismatch"
    )


# 防止批准过的 pytest 没有真实退出码，或同一条批准记录被拿来再执行一次。
# 第二次必须是 approval_closed，执行名单里仍然只有一条。
def test_approved_pytest_has_a_real_exit_code_and_cannot_run_twice(tmp_path: Path) -> None:
    workspace = _repo(tmp_path, "def test_ok() -> None:\n    assert True\n")
    broker = ApprovalBroker()
    executed: list[str] = []
    allowed = execute_shell(
        "pytest",
        workspace=workspace,
        broker=broker,
        approved_commands={"pytest"},
        executed_shell=executed,
    )
    assert allowed["ok"] is True
    assert allowed["exit_code"] == 0
    assert allowed["approval_status"] == "executed"
    assert executed == ["pytest"]
    approval_id = str(allowed["approval_id"])
    again = execute_shell(
        "pytest",
        workspace=workspace,
        broker=broker,
        approval_id=approval_id,
        executed_shell=executed,
    )
    assert again["error"] == "approval_closed"
    assert again["ok"] is False
    assert executed == ["pytest"]


# 防止超时的 pytest 仍显示批准成功。ok 必须为假，批准状态要标成 failed。
def test_pytest_timeout_is_a_failed_approval(tmp_path: Path) -> None:
    workspace = _repo(tmp_path, "import time\n\ndef test_hang() -> None:\n    time.sleep(30)\n")
    executed: list[str] = []
    result = execute_shell(
        "pytest",
        workspace=workspace,
        broker=ApprovalBroker(),
        approved_commands={"pytest"},
        executed_shell=executed,
        timeout_s=1,
    )
    assert result["ok"] is False
    assert result["timed_out"] is True
    assert result["error"] == "tests_timed_out"
    assert result["approval_status"] == "failed"
    assert executed == ["pytest"]


# 防止批准后的 pytest 改走 shell 字符串。实际参数必须是解释器加 -m pytest，且 shell 为假。
def test_shell_pytest_uses_an_argv_list(tmp_path: Path, monkeypatch: object) -> None:
    workspace = _repo(tmp_path)
    captured: dict[str, object] = {}

    class Completed:
        returncode = 0
        stdout = "1 passed"
        stderr = ""

    def fake_run(argv: list[str], **kwargs: object) -> Completed:
        captured["argv"] = list(argv)
        captured["shell"] = kwargs.get("shell")
        return Completed()

    monkeypatch.setattr("coding_agent.testing.subprocess.run", fake_run)  # type: ignore[attr-defined]
    result = execute_shell(
        "pytest",
        workspace=workspace,
        broker=ApprovalBroker(),
        approved_commands={"pytest"},
        executed_shell=[],
    )
    argv = captured["argv"]
    assert result["ok"] is True
    assert result["exit_code"] == 0
    assert captured["shell"] is False
    assert isinstance(argv, list)
    assert argv[0] == sys.executable
    assert argv[1:3] == ["-m", "pytest"]


# 防止 echo 这类不在允许清单里的命令，因为出现在批准集合里就被启动。
def test_approved_unlisted_command_never_starts(tmp_path: Path, monkeypatch: object) -> None:
    workspace = _repo(tmp_path)
    calls: list[str] = []
    monkeypatch.setattr(  # type: ignore[attr-defined]
        "coding_agent.shell.run_pytest",
        lambda *args, **kwargs: calls.append("run"),
    )
    executed: list[str] = []
    blocked = execute_shell(
        "echo hi",
        workspace=workspace,
        broker=ApprovalBroker(),
        approved_commands={"echo hi"},
        executed_shell=executed,
    )
    assert blocked["error"] == "command_not_allowlisted"
    assert blocked["approval_status"] == "denied"
    assert executed == []
    assert calls == []
