# 学习路线：Project 10 · 批准记录由宿主保管，工具表不能给自己盖章。
# 一条记录绑住命令原文、目录、策略摘要、工具调用编号和完整参数的哈希。
# 对不上就不能执行。拒绝、否决、已执行、已失败都是终态，同一条批准不能再跑一次。
# 用户已经同意只表示批准状态。工具有没有执行成功，要看检查点，不看这一条。
# 这里不启动进程。进程以后如果出现，也不是沙箱。

"""Host-owned approval records for one exact tool command."""

from __future__ import annotations

import copy
import hashlib
import json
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


APPROVAL_STATUS_VALUES = {status.value for status in ApprovalStatus}
_REVIEW_SOURCES = {
    ApprovalStatus.PENDING,
    ApprovalStatus.USER_APPROVED,
    ApprovalStatus.REVALIDATED,
}
_TERMINAL = {
    ApprovalStatus.USER_REJECTED,
    ApprovalStatus.DENIED,
    ApprovalStatus.EXECUTED,
    ApprovalStatus.FAILED,
}


def argument_digest(argument: str) -> str:
    """SHA-256 of the full argument. The preview used in traces is not the input."""
    canonical = json.dumps(
        {"argument": argument},
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class ApprovalSnapshot:
    approval_id: str
    command: str
    cwd: str
    policy_digest: str
    status: ApprovalStatus
    error: str | None = None
    tool_call_id: str = ""
    tool_name: str = ""
    argument_hash: str = ""


class _Record:
    def __init__(
        self,
        *,
        command: str,
        cwd: str,
        policy_digest: str,
        tool_call_id: str = "",
        tool_name: str = "",
        argument_hash: str = "",
        approval_id: str | None = None,
        status: ApprovalStatus = ApprovalStatus.PENDING,
        error: str | None = None,
    ) -> None:
        self.approval_id = approval_id or f"apr_{uuid4().hex}"
        self.command = command
        self.cwd = cwd
        self.policy_digest = policy_digest
        self.tool_call_id = tool_call_id
        self.tool_name = tool_name
        self.argument_hash = argument_hash
        self.status = status
        self.error = error

    def snapshot(self) -> ApprovalSnapshot:
        return ApprovalSnapshot(
            approval_id=self.approval_id,
            command=self.command,
            cwd=self.cwd,
            policy_digest=self.policy_digest,
            status=self.status,
            error=self.error,
            tool_call_id=self.tool_call_id,
            tool_name=self.tool_name,
            argument_hash=self.argument_hash,
        )

    def to_dict(self) -> dict[str, object]:
        return {
            "approval_id": self.approval_id,
            "command": self.command,
            "cwd": self.cwd,
            "policy_digest": self.policy_digest,
            "status": self.status.value,
            "error": self.error,
            "tool_call_id": self.tool_call_id,
            "tool_name": self.tool_name,
            "argument_hash": self.argument_hash,
        }

    @classmethod
    def from_dict(cls, payload: dict[str, object]) -> _Record:
        status_text = payload.get("status")
        if not isinstance(status_text, str) or status_text not in APPROVAL_STATUS_VALUES:
            raise StateError("invalid_approval")
        approval_id = payload.get("approval_id")
        command = payload.get("command")
        cwd = payload.get("cwd")
        policy = payload.get("policy_digest")
        if not all(isinstance(item, str) and item for item in (approval_id, command, cwd, policy)):
            raise StateError("invalid_approval")
        error = payload.get("error")
        if error is not None and not isinstance(error, str):
            raise StateError("invalid_approval")
        return cls(
            approval_id=str(approval_id),
            command=str(command),
            cwd=str(cwd),
            policy_digest=str(policy),
            tool_call_id=_stored_text(payload.get("tool_call_id", "")),
            tool_name=_stored_text(payload.get("tool_name", "")),
            argument_hash=_stored_text(payload.get("argument_hash", "")),
            status=ApprovalStatus(status_text),
            error=error,
        )


class ApprovalBroker:
    """Only these methods change status. Snapshots are copies."""

    def __init__(self) -> None:
        self._records: dict[str, _Record] = {}

    def request(
        self,
        command: str,
        *,
        cwd: str,
        policy_digest: str,
        tool_call_id: str = "",
        tool_name: str = "",
        argument_hash: str = "",
    ) -> ApprovalSnapshot:
        """Create a pending record. Creating one does not approve it."""
        record = _Record(
            command=command,
            cwd=cwd,
            policy_digest=policy_digest,
            tool_call_id=tool_call_id,
            tool_name=tool_name,
            argument_hash=argument_hash,
        )
        self._records[record.approval_id] = record
        return record.snapshot()

    def has(self, approval_id: str) -> bool:
        return approval_id in self._records

    def get(self, approval_id: str) -> ApprovalSnapshot:
        return self._require(approval_id).snapshot()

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
        tool_call_id: str = "",
        argument_hash: str = "",
    ) -> str | None:
        """Return an error code, or None when this exact binding may continue."""
        record = self._require(approval_id)
        if record.status == ApprovalStatus.PENDING:
            return "approval_required"
        if record.status == ApprovalStatus.USER_REJECTED:
            return "approval_rejected"
        if record.status != ApprovalStatus.USER_APPROVED:
            return "approval_closed"
        if (
            record.command != command
            or record.cwd != cwd
            or record.policy_digest != policy_digest
            or record.argument_hash != argument_hash
            or record.tool_call_id != tool_call_id
        ):
            # 绑定对不上就否决。不能拿这条批准去跑另一条命令或另一组参数。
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

    def close_after_review(self, approval_id: str, *, status: ApprovalStatus) -> ApprovalSnapshot:
        """Close an unresolved record. This does not run the tool.

        ``EXECUTED`` is not a review target. A person can record that the
        effect already happened on the checkpoint; the approval itself stays
        closed so the command cannot run again.
        """
        if status not in {ApprovalStatus.USER_REJECTED, ApprovalStatus.FAILED, ApprovalStatus.DENIED}:
            raise StateError("invalid_review")
        record = self._require(approval_id)
        if record.status in _TERMINAL:
            return record.snapshot()
        if record.status not in _REVIEW_SOURCES:
            raise StateError("approval_closed")
        record.status = status
        record.error = "closed_after_review"
        return record.snapshot()

    def export_records(self) -> list[dict[str, object]]:
        """Copy the records. Later status changes do not rewrite this list."""
        return [copy.deepcopy(record.to_dict()) for record in self._records.values()]

    def load_missing(self, payloads: list[dict[str, object]]) -> None:
        """Load stored records that this process does not already hold.

        An in-memory decision wins. A saved pending record must not cover a
        newer approve or reject on the same object.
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
            raise StateError(f"approval cannot move from {record.status.value} to {target.value}")
        record.status = target


def _stored_text(value: object) -> str:
    if not isinstance(value, str):
        raise StateError("invalid_approval")
    return value
