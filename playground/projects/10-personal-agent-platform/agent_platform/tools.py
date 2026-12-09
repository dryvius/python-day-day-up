# 学习路线：Project 10 · 工具只来自这张表。
# read_note 不需要批准。run_command 先留下批准编号，宿主同意后才可能记下命令。
# 未批准、绑定被换掉、危险命令、不在名单里的命令，都不会写入 executed。
# 本模块不启动进程，也不把命令交给 shell。名单和批准都不是沙箱。

"""Local tool table. Dangerous commands need an exact host approval."""

from __future__ import annotations

import hashlib

from agent_platform.approval import ApprovalBroker
from agent_platform.errors import StateError

POLICY_VERSION = "agent-platform-tools-v1|run_command=record ok|shell=false"
EXACT_COMMAND = "record ok"
_DANGEROUS_TOKENS = ("rm", "sudo", "mkfs", "shutdown")
_SHELL_MARKS = ("&&", "|", ">", "<", ";")
_NOTES = {"n1": "窗口只保留最近几轮。"}


def policy_digest() -> str:
    """Digest of this table's allowlist. A later policy does not match an old approval."""
    return hashlib.sha256(POLICY_VERSION.encode("utf-8")).hexdigest()


class ToolTable:
    """Safe notes and one dangerous command that never leaves this process."""

    def __init__(self, *, cwd: str, broker: ApprovalBroker | None = None) -> None:
        if cwd == "":
            raise StateError("invalid_cwd")
        self.cwd = cwd
        self.broker = broker if broker is not None else ApprovalBroker()
        self.executed: list[str] = []

    def call(
        self,
        name: str,
        *,
        argument: str = "",
        approval_id: str | None = None,
    ) -> dict[str, object]:
        """Run one named tool. Unknown names and blocked commands leave executed unchanged."""
        if name == "read_note":
            return self._read_note(argument)
        if name == "run_command":
            return self._run_command(argument, approval_id)
        return {"ok": False, "error": "unknown_tool", "name": name, "executed": False}

    def _read_note(self, note_id: str) -> dict[str, object]:
        text = _NOTES.get(note_id)
        if text is None:
            return {"ok": False, "error": "unknown_note", "name": "read_note", "executed": False}
        return {"ok": True, "error": None, "name": "read_note", "text": text, "executed": False}

    def _run_command(self, command: str, approval_id: str | None) -> dict[str, object]:
        if command == "":
            return {"ok": False, "error": "empty_command", "name": "run_command", "executed": False}
        # 还没有批准编号时先停。危险与否要等宿主同意并且绑定对上以后才检查。
        if approval_id is None:
            snapshot = self.broker.request(command, cwd=self.cwd, policy_digest=policy_digest())
            return _stopped(snapshot.approval_id, "approval_required")
        error = self.broker.revalidate(
            approval_id,
            command=command,
            cwd=self.cwd,
            policy_digest=policy_digest(),
        )
        if error is not None:
            return _stopped(approval_id, error)
        if _is_dangerous(command):
            self.broker.deny(approval_id, "dangerous_command")
            return _stopped(approval_id, "dangerous_command")
        if command != EXACT_COMMAND:
            self.broker.deny(approval_id, "command_not_allowlisted")
            return _stopped(approval_id, "command_not_allowlisted")
        self.broker.mark_revalidated(approval_id)
        self.executed.append(command)
        finished = self.broker.finish(approval_id, passed=True, error=None)
        return {
            "ok": True,
            "error": None,
            "name": "run_command",
            "approval_id": approval_id,
            "approval_status": finished.status.value,
            "executed": True,
        }


def _stopped(approval_id: str, error: str) -> dict[str, object]:
    return {
        "ok": False,
        "error": error,
        "name": "run_command",
        "approval_id": approval_id,
        "executed": False,
    }


def _is_dangerous(command: str) -> bool:
    parts = command.split()
    if parts and parts[0] in _DANGEROUS_TOKENS:
        return True
    return any(mark in command for mark in _SHELL_MARKS)
