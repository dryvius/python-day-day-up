# 这个文件在学：命令文本不会交给系统 shell，能到达进程的只有精确字符串 pytest。
# 宿主可以预先记下“人已经同意”，但编程助手仍然不能自己批准。
# 执行前会再核对命令、目录和策略摘要；对不上就拒绝，批准不能换成别的命令。
# 它不负责写文件。pytest 子进程不是沙箱，只是带超时的本地进程。

"""Run one allowlisted command after approval and a second policy check.

The command text is never passed to a shell. The only command that can reach a
process is the exact string ``pytest``, and that process is the existing pytest
runner. ``approved_commands`` only records a host decision for old tests; the
agent still cannot approve itself.
"""

from __future__ import annotations

import hashlib
import logging

from coding_agent.approval import ApprovalBroker, ApprovalStatus
from coding_agent.errors import StateError
from coding_agent.testing import run_pytest
from coding_agent.workspace import Workspace

logger = logging.getLogger(__name__)

EXACT_PYTEST = "pytest"
_POLICY = "pytest-exact-v1|display=pytest|shell=false|cwd=workspace"


# 把当前允许策略收成摘要。批准记录绑的是这份摘要，策略一变，旧批准就对不上。
def policy_digest() -> str:
    return hashlib.sha256(_POLICY.encode("utf-8")).hexdigest()


# 先取得或复用批准，再复核绑定；只有精确的 pytest 才会进入测试进程。
def execute_shell(
    command: str,
    *,
    workspace: Workspace,
    broker: ApprovalBroker,
    approved_commands: set[str] | None = None,
    executed_shell: list[str] | None = None,
    approval_id: str | None = None,
    tool_call_id: str = "",
    timeout_s: float = 30.0,
    max_output_chars: int = 4_000,
) -> dict[str, object]:
    """Approve from the host seed when asked, re-check the binding, then maybe run."""
    cwd = str(workspace.root)
    try:
        if approval_id is None:
            snapshot = broker.request(
                command,
                cwd=cwd,
                policy_digest=policy_digest(),
                tool_call_id=tool_call_id,
            )
            approval_id = snapshot.approval_id
            if command in (approved_commands or set()):
                broker.approve(approval_id)  # 宿主种子代为同意；模型自己没有批准权
        error = _gate(
            broker,
            approval_id,
            command=command,
            cwd=cwd,
            tool_call_id=tool_call_id,
        )
    except StateError as exc:
        if str(exc) == "unknown approval":
            return _unknown(approval_id)
        raise
    if error is not None:
        logger.info("shell denied approval_id=%s error=%s", approval_id, error)
        return _denied(approval_id, broker.get(approval_id).status, error)
    # 能走到这里的命令必须是精确的 pytest；这个子进程不是沙箱。
    result = run_pytest(
        workspace,
        timeout_s=timeout_s,
        max_output_chars=max_output_chars,
    )
    if executed_shell is not None:
        executed_shell.append(command)
    finished = broker.finish(
        approval_id,
        passed=result.passed,
        exit_code=result.exit_code,
        error=result.error,
    )
    output = result.stdout
    if result.stderr:
        output = f"{output}\n{result.stderr}".strip()
    body: dict[str, object] = {
        "ok": result.passed,
        "output": output,
        "preview": output[:500],
        "approval_id": approval_id,
        "approval_status": finished.status.value,
        "exit_code": result.exit_code,
        "duration_ms": result.duration_ms,
        "timed_out": result.timed_out,
    }
    if not result.passed:
        body["error"] = result.error or "tests_failed"
    logger.info(
        "shell finish approval_id=%s status=%s exit_code=%s",
        approval_id,
        finished.status.value,
        result.exit_code,
    )
    return body


def _gate(
    broker: ApprovalBroker,
    approval_id: str,
    *,
    command: str,
    cwd: str,
    tool_call_id: str,
) -> str | None:
    mismatch = broker.revalidate(
        approval_id,
        command=command,
        cwd=cwd,
        policy_digest=policy_digest(),
        tool_call_id=tool_call_id,
    )
    if mismatch is not None:
        return mismatch
    if _is_dangerous(command):
        broker.deny(approval_id, "dangerous_command")
        return "dangerous_command"
    if command != EXACT_PYTEST:
        broker.deny(approval_id, "command_not_allowlisted")  # 批准不能换成别的命令再执行
        return "command_not_allowlisted"
    broker.mark_revalidated(approval_id)
    return None


def _is_dangerous(command: str) -> bool:
    from coding_agent.tools import is_dangerous

    return is_dangerous(command)


def _unknown(approval_id: str | None) -> dict[str, object]:
    return {
        "ok": False,
        "error": "unknown_approval",
        "output": "",
        "preview": "",
        "approval_id": approval_id,
        "approval_status": "unknown",
        "exit_code": None,
        "duration_ms": 0,
        "timed_out": False,
    }


def _denied(approval_id: str, status: ApprovalStatus, error: str) -> dict[str, object]:
    return {
        "ok": False,
        "error": error,
        "output": "",
        "preview": "",
        "approval_id": approval_id,
        "approval_status": status.value,
        "exit_code": None,
        "duration_ms": 0,
        "timed_out": False,
    }
