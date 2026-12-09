# 学习路线：Project 10 · 批准记录由宿主保管，工具表不能给自己盖章。
# 一条记录绑住命令原文、目录和策略摘要。三者对不上就不能执行。
# 拒绝、否决、已执行、已失败都是终态，同一条批准不能再跑一次。
# 这里不启动进程。进程以后如果出现，也不是沙箱。

"""Host-owned approval records for one exact tool command."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from uuid import uuid4

from agent_platform.errors import StateError


class ApprovalStatus(Enum):
    PENDING = "pending"
    USER_APPROVED = "user_approved"
    USER_REJECTED = "user_rejected"
    REVALIDATED = "revalidated"
    DENIED = "denied"
    EXECUTED = "executed"
    FAILED = "failed"


@dataclass(frozen=True)
class ApprovalSnapshot:
    approval_id: str
    command: str
    cwd: str
    policy_digest: str
    status: ApprovalStatus
    error: str | None = None


class _Record:
    def __init__(self, *, command: str, cwd: str, policy_digest: str) -> None:
        self.approval_id = f"apr_{uuid4().hex}"
        self.command = command
        self.cwd = cwd
        self.policy_digest = policy_digest
        self.status = ApprovalStatus.PENDING
        self.error: str | None = None

    def snapshot(self) -> ApprovalSnapshot:
        return ApprovalSnapshot(
            approval_id=self.approval_id,
            command=self.command,
            cwd=self.cwd,
            policy_digest=self.policy_digest,
            status=self.status,
            error=self.error,
        )


class ApprovalBroker:
    """Only these methods change status. Snapshots are copies."""

    def __init__(self) -> None:
        self._records: dict[str, _Record] = {}

    def request(self, command: str, *, cwd: str, policy_digest: str) -> ApprovalSnapshot:
        """Create a pending record. Creating one does not approve it."""
        record = _Record(command=command, cwd=cwd, policy_digest=policy_digest)
        self._records[record.approval_id] = record
        return record.snapshot()

    def approve(self, approval_id: str) -> ApprovalSnapshot:
        """The host agrees. A pending record is the only one that can move."""
        record = self._require(approval_id)
        self._move(record, ApprovalStatus.PENDING, ApprovalStatus.USER_APPROVED)
        return record.snapshot()

    def reject(self, approval_id: str) -> ApprovalSnapshot:
        record = self._require(approval_id)
        self._move(record, ApprovalStatus.PENDING, ApprovalStatus.USER_REJECTED)
        record.error = "approval_rejected"
        return record.snapshot()

    def revalidate(
        self,
        approval_id: str,
        *,
        command: str,
        cwd: str,
        policy_digest: str,
    ) -> str | None:
        """Return an error code, or None when this exact binding may continue."""
        record = self._require(approval_id)
        if record.status == ApprovalStatus.PENDING:
            return "approval_required"
        if record.status == ApprovalStatus.USER_REJECTED:
            return "approval_rejected"
        if record.status != ApprovalStatus.USER_APPROVED:
            return "approval_closed"
        if record.command != command or record.cwd != cwd or record.policy_digest != policy_digest:
            # 绑定对不上就否决。不能拿这条批准去跑另一条命令。
            record.status = ApprovalStatus.DENIED
            record.error = "approval_mismatch"
            return "approval_mismatch"
        return None

    def deny(self, approval_id: str, error: str) -> ApprovalSnapshot:
        record = self._require(approval_id)
        if record.status != ApprovalStatus.USER_APPROVED:
            raise StateError("only an approved command can be denied by policy")
        record.status = ApprovalStatus.DENIED
        record.error = error
        return record.snapshot()

    def mark_revalidated(self, approval_id: str) -> ApprovalSnapshot:
        record = self._require(approval_id)
        self._move(record, ApprovalStatus.USER_APPROVED, ApprovalStatus.REVALIDATED)
        return record.snapshot()

    def finish(self, approval_id: str, *, passed: bool, error: str | None) -> ApprovalSnapshot:
        record = self._require(approval_id)
        target = ApprovalStatus.EXECUTED if passed else ApprovalStatus.FAILED
        self._move(record, ApprovalStatus.REVALIDATED, target)
        record.error = error
        return record.snapshot()

    def _require(self, approval_id: str) -> _Record:
        record = self._records.get(approval_id)
        if record is None:
            raise StateError("unknown approval")
        return record

    def _move(self, record: _Record, source: ApprovalStatus, target: ApprovalStatus) -> None:
        if record.status != source:
            raise StateError(f"approval cannot move from {record.status.value} to {target.value}")
        record.status = target
