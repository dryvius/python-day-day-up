# 这个文件在学：危险命令的批准记录由宿主保管，编程助手不能给自己盖章。
# 一条记录绑住命令原文、工作区目录和策略摘要；三者对不上就不能执行。
# 状态只能按固定方向走：待批准、已批准、复核通过，然后才是已执行或失败。
# 拒绝、策略否决、已执行、已失败都是终态，同一条批准不能再跑一次。
# 它不负责真正启动进程，也不检查命令是不是 pytest。

"""Host-owned approval records for shell commands.

The agent cannot approve itself. A record binds the exact command text, the
workspace directory, and the policy digest. Rejected, denied, executed, and
failed records do not run again.
"""

from __future__ import annotations

import copy
from dataclasses import dataclass
from enum import Enum
from uuid import uuid4

from coding_agent.errors import StateError


# 批准记录的生命周期。终态不能再回到“可以执行”。
class ApprovalStatus(Enum):
    PENDING = "pending"
    USER_APPROVED = "user_approved"
    USER_REJECTED = "user_rejected"
    REVALIDATED = "revalidated"
    DENIED = "denied"
    EXECUTED = "executed"
    FAILED = "failed"


# 给外部看的一份拷贝。改这份拷贝不会改仓库里的真实记录。
@dataclass(frozen=True)
class ApprovalSnapshot:
    approval_id: str
    command: str
    cwd: str
    policy_digest: str
    status: ApprovalStatus
    error: str | None = None
    exit_code: int | None = None
    tool_call_id: str = ""


# 仓库内部的可变记录。外面只能拿到快照，不能直接改状态。
class _Record:
    def __init__(
        self,
        *,
        command: str,
        cwd: str,
        policy_digest: str,
        tool_call_id: str = "",
        approval_id: str | None = None,
        status: ApprovalStatus = ApprovalStatus.PENDING,
        error: str | None = None,
        exit_code: int | None = None,
    ) -> None:
        self.approval_id = approval_id or f"apr_{uuid4().hex}"
        self.command = command
        self.cwd = cwd
        self.policy_digest = policy_digest
        self.tool_call_id = tool_call_id
        self.status = status
        self.error = error
        self.exit_code = exit_code

    # 抄出当前状态。调用方拿到的是副本，不是这条记录本身。
    def snapshot(self) -> ApprovalSnapshot:
        return ApprovalSnapshot(
            approval_id=self.approval_id,
            command=self.command,
            cwd=self.cwd,
            policy_digest=self.policy_digest,
            status=self.status,
            error=self.error,
            exit_code=self.exit_code,
            tool_call_id=self.tool_call_id,
        )

    def to_dict(self) -> dict[str, object]:
        return {
            "approval_id": self.approval_id,
            "command": self.command,
            "cwd": self.cwd,
            "policy_digest": self.policy_digest,
            "status": self.status.value,
            "error": self.error,
            "exit_code": self.exit_code,
            "tool_call_id": self.tool_call_id,
        }

    @classmethod
    def from_dict(cls, payload: dict[str, object]) -> _Record:
        status_text = payload.get("status")
        if not isinstance(status_text, str):
            raise StateError("invalid_approval")
        try:
            status = ApprovalStatus(status_text)
        except ValueError as exc:
            raise StateError("invalid_approval") from exc
        approval_id = payload.get("approval_id")
        command = payload.get("command")
        cwd = payload.get("cwd")
        policy = payload.get("policy_digest")
        if not all(isinstance(item, str) and item for item in (approval_id, command, cwd, policy)):
            raise StateError("invalid_approval")
        error = payload.get("error")
        exit_code = payload.get("exit_code")
        tool_call_id = payload.get("tool_call_id", "")
        if error is not None and not isinstance(error, str):
            raise StateError("invalid_approval")
        if exit_code is not None and (isinstance(exit_code, bool) or not isinstance(exit_code, int)):
            raise StateError("invalid_approval")
        if not isinstance(tool_call_id, str):
            raise StateError("invalid_approval")
        return cls(
            approval_id=str(approval_id),
            command=str(command),
            cwd=str(cwd),
            policy_digest=str(policy),
            tool_call_id=tool_call_id,
            status=status,
            error=error,
            exit_code=exit_code,
        )


# 唯一允许改批准状态的地方。每次对外都返回快照，避免调用方改内部对象。
class ApprovalBroker:
    """Only these methods change status. Snapshots are copies."""

    def __init__(self) -> None:
        self._records: dict[str, _Record] = {}

    # 为一条命令新建待批准记录。新建本身不等于同意执行。
    def request(
        self,
        command: str,
        *,
        cwd: str,
        policy_digest: str,
        tool_call_id: str = "",
    ) -> ApprovalSnapshot:
        record = _Record(
            command=command,
            cwd=cwd,
            policy_digest=policy_digest,
            tool_call_id=tool_call_id,
        )
        self._records[record.approval_id] = record
        return record.snapshot()

    def has(self, approval_id: str) -> bool:
        return approval_id in self._records

    # 按编号查看当前快照。编号不存在说明记忆里没有这条批准。
    def get(self, approval_id: str) -> ApprovalSnapshot:
        return self._require(approval_id).snapshot()

    # 人同意一条还在等待的记录。已经拒绝或已经跑过的记录不能再批准。
    def approve(self, approval_id: str) -> ApprovalSnapshot:
        record = self._require(approval_id)
        self._move(record, ApprovalStatus.PENDING, ApprovalStatus.USER_APPROVED)
        return record.snapshot()

    # 人拒绝一条还在等待的记录，并把它收成终态。
    def reject(self, approval_id: str) -> ApprovalSnapshot:
        record = self._require(approval_id)
        self._move(record, ApprovalStatus.PENDING, ApprovalStatus.USER_REJECTED)
        record.error = "approval_rejected"
        return record.snapshot()

    # 执行前再核对：必须是“人已同意”，而且命令、目录、策略摘要都没被换掉。
    def revalidate(
        self,
        approval_id: str,
        *,
        command: str,
        cwd: str,
        policy_digest: str,
        tool_call_id: str = "",
    ) -> str | None:
        """Return an error code, or None when the record may be executed."""
        record = self._require(approval_id)
        if record.status == ApprovalStatus.PENDING:
            return "approval_required"
        if record.status == ApprovalStatus.USER_REJECTED:
            return "approval_rejected"
        if record.status != ApprovalStatus.USER_APPROVED:
            return "approval_closed"  # 已执行、已失败或已否决的批准不能再跑
        if (
            record.command != command
            or record.cwd != cwd
            or record.policy_digest != policy_digest
            or record.tool_call_id != tool_call_id
        ):
            record.status = ApprovalStatus.DENIED  # 绑定对不上就否决，不能换一条命令复用旧批准
            record.error = "approval_mismatch"
            return "approval_mismatch"
        return None

    # 核对通过后，把“已同意”推进到“可以执行”。这一步还没有启动进程。
    def mark_revalidated(self, approval_id: str) -> ApprovalSnapshot:
        record = self._require(approval_id)
        self._move(record, ApprovalStatus.USER_APPROVED, ApprovalStatus.REVALIDATED)
        return record.snapshot()

    # 策略在人同意之后仍然否决，例如命令其实是危险的。只有已同意的记录能走这里。
    def deny(self, approval_id: str, error: str) -> ApprovalSnapshot:
        record = self._require(approval_id)
        if record.status != ApprovalStatus.USER_APPROVED:
            raise StateError("only an approved command can be denied by policy")
        record.status = ApprovalStatus.DENIED
        record.error = error
        return record.snapshot()

    # 进程结束后封存结果。成功是已执行，失败是已失败，两条都不能再执行一次。
    def finish(
        self,
        approval_id: str,
        *,
        passed: bool,
        exit_code: int | None,
        error: str | None,
    ) -> ApprovalSnapshot:
        record = self._require(approval_id)
        target = ApprovalStatus.EXECUTED if passed else ApprovalStatus.FAILED
        self._move(record, ApprovalStatus.REVALIDATED, target)
        record.exit_code = exit_code
        record.error = error
        return record.snapshot()

    def export_records(self) -> list[dict[str, object]]:
        """Copy the records. Later status changes do not rewrite this list."""
        return [copy.deepcopy(record.to_dict()) for record in self._records.values()]

    def load_missing(self, payloads: list[dict[str, object]]) -> None:
        """Load saved records this process does not already hold.

        An in-memory approve or reject wins over the copy that was saved earlier.
        """
        for payload in payloads:
            approval_id = payload.get("approval_id")
            if not isinstance(approval_id, str) or approval_id in self._records:
                continue
            self._records[approval_id] = _Record.from_dict(payload)

    def _require(self, approval_id: str) -> _Record:
        record = self._records.get(approval_id)
        if record is None:
            raise StateError("unknown approval")
        return record

    def _move(self, record: _Record, source: ApprovalStatus, target: ApprovalStatus) -> None:
        if record.status != source:
            # 批准不能跳步，也不能从终态再执行一次。
            raise StateError(f"approval cannot move from {record.status.value} to {target.value}")
        record.status = target
