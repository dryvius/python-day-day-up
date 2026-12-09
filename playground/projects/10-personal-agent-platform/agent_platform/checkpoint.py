# 学习路线：Project 10 · 有副作用的调用先记下意图，再决定它停在哪一相。
# 批准请求不是执行完成。用户同意也不是执行完成。只有工具真正成功才是 completed。
# intent 或 executing 在结果落盘前中断，恢复时停在 resume_needs_review，不自动再跑。
# 审批记录和检查点写在同一份会话文件里。两边对不上就进入人工复核，不自动放行。
# 参数身份是完整参数的 SHA-256。trace 里的截断预览不能拿来当哈希。
# 这里没有任务队列，也没有后台 worker，也不保证 exactly-once。

"""Checkpoint phases for one tool call. Approval state stays on the broker."""

from __future__ import annotations

import json
import re
from uuid import uuid4

from agent_platform.approval import ApprovalBroker, ApprovalSnapshot, ApprovalStatus, argument_digest
from agent_platform.errors import StateError
from agent_platform.session import UNCERTAIN_CHECKPOINT_PHASES, Session, SessionStore
from agent_platform.tools import ToolTable, policy_digest

PREVIEW_CHARS = 80
_TOOL_CALL_ID = re.compile(r"[A-Za-z0-9_-]{1,64}")
_SIDE_EFFECTS = {"run_command"}
_POLICY_DENIALS = {"dangerous_command", "command_not_allowlisted", "approval_mismatch"}
_REVIEW_DECISIONS = {"rejected", "failed", "denied", "completed"}
_REVIEW_APPROVAL = {
    "rejected": ApprovalStatus.USER_REJECTED,
    "failed": ApprovalStatus.FAILED,
    "denied": ApprovalStatus.DENIED,
    # 人确认副作用已经发生时，检查点可以记 completed。批准不能记成 executed。
    "completed": ApprovalStatus.DENIED,
}
_EXPECTED_APPROVAL = {
    "waiting_approval": ApprovalStatus.PENDING,
    "rejected": ApprovalStatus.USER_REJECTED,
    "denied": ApprovalStatus.DENIED,
    "failed": ApprovalStatus.FAILED,
    "completed": ApprovalStatus.EXECUTED,
}


def run_tool(
    session: Session,
    table: ToolTable,
    store: SessionStore,
    *,
    tool_call_id: str,
    name: str,
    argument: str = "",
    approval_id: str | None = None,
) -> dict[str, object]:
    """Run, replay, or stop. A side effect with an unknown result is not run again."""
    checked = _require_tool_call_id(tool_call_id)
    if not session.trace_id:
        session.trace_id = f"trc_{uuid4().hex}"
    _hydrate(session, table.broker)
    if session.open_intent() is not None:
        # intent、executing、resume_needs_review 都还不能确定副作用有没有发生。
        return _stop_review(session, store, table.broker, name=name)
    current = session.checkpoint_for(checked)
    if current is not None:
        return _resume_checkpoint(
            session,
            table,
            store,
            current=current,
            name=name,
            argument=argument,
            approval_id=approval_id,
        )
    if name not in _SIDE_EFFECTS:
        return _run_plain(session, table, store, name=name, argument=argument)
    if approval_id:
        # 没有检查点的批准编号不能单独放行。
        _trace(session, type="tool", name=name, status="approval_mismatch", preview=_preview(argument))
        _persist(session, store, table.broker)
        return _stopped("approval_mismatch")
    digest = argument_digest(argument)
    session.begin_intent(
        checked,
        name,
        {"argument": _preview(argument)},
        argument_hash=digest,
        policy_digest=policy_digest(),
    )
    _persist(session, store, table.broker)
    result = table.call(name, argument=argument, tool_call_id=checked)
    return _commit_tool_result(
        session,
        table,
        store,
        tool_call_id=checked,
        name=name,
        argument=argument,
        result=result,
    )


def save_approvals(session: Session, broker: ApprovalBroker, store: SessionStore) -> None:
    """Store the broker on the session. This does not execute a tool."""
    _hydrate(session, broker)
    session.approvals = broker.export_records()
    store.save(session)


def resolve_review(
    session: Session,
    broker: ApprovalBroker,
    store: SessionStore,
    tool_call_id: str,
    *,
    phase: str,
    note: str,
) -> dict[str, object]:
    """Record a human decision for an uncertain call. The tool is not run."""
    checked = _require_tool_call_id(tool_call_id)
    if phase not in _REVIEW_DECISIONS:
        raise StateError("invalid_review")
    if not isinstance(note, str) or note.strip() == "":
        raise StateError("invalid_review")
    current = session.checkpoint_for(checked)
    if current is None or current.get("phase") not in UNCERTAIN_CHECKPOINT_PHASES:
        raise StateError("review_not_required")
    _hydrate(session, broker)
    approval_id = current.get("approval_id")
    if isinstance(approval_id, str) and approval_id and broker.has(approval_id):
        snapshot = broker.get(approval_id)
        if snapshot.tool_call_id in {"", checked}:
            broker.close_after_review(approval_id, status=_REVIEW_APPROVAL[phase])
    recorded: dict[str, object] = {
        "ok": phase == "completed",
        "error": None if phase == "completed" else phase,
        "executed": False,
        "review_note": note.strip(),
    }
    session.update_checkpoint(checked, phase=phase, result=recorded, reviewed=True)
    _trace(session, type="review", name=str(current.get("name") or ""), status=phase, preview=_preview(note))
    _persist(session, store, broker)
    return {"ok": phase == "completed", "stop_reason": phase, "result": recorded, "executed": False}


def _resume_checkpoint(
    session: Session,
    table: ToolTable,
    store: SessionStore,
    *,
    current: dict[str, object],
    name: str,
    argument: str,
    approval_id: str | None,
) -> dict[str, object]:
    checked = str(current["tool_call_id"])
    phase = str(current.get("phase") or "")
    if name != str(current.get("name") or ""):
        _trace(session, type="tool", name=name, status="tool_mismatch", preview=_preview(argument))
        _persist(session, store, table.broker)
        return _stopped("tool_mismatch")
    if phase in UNCERTAIN_CHECKPOINT_PHASES:
        return _stop_review(session, store, table.broker, name=name)
    if current.get("reviewed") is True:
        if argument_digest(argument) != str(current.get("argument_hash") or ""):
            _trace(session, type="tool", name=name, status="argument_mismatch", preview=_preview(argument))
            _persist(session, store, table.broker)
            return _stopped("argument_mismatch")
        return _replay_saved(session, store, table.broker, current=current, name=name, stop_reason=_saved_stop(phase))
    if _stored_disagreement(table.broker, current):
        # 文件里的批准和检查点不是一对。不能自动执行，也不能把旧结果交回去。
        return _mark_inconsistent(session, store, table.broker, tool_call_id=checked, name=name)
    if argument_digest(argument) != str(current.get("argument_hash") or ""):
        # 参数变了就不能沿用这条调用上的批准或结果。原记录保持不动。
        _trace(session, type="tool", name=name, status="argument_mismatch", preview=_preview(argument))
        _persist(session, store, table.broker)
        return _stopped("argument_mismatch")
    if phase in {"rejected", "failed", "denied"}:
        return _return_terminal(session, table, store, current=current, name=name, argument=argument)
    if phase == "completed":
        return _replay_completed(session, table, store, current=current, name=name, argument=argument)
    if phase == "waiting_approval":
        return _continue_waiting(
            session,
            table,
            store,
            current=current,
            name=name,
            argument=argument,
            approval_id=approval_id,
        )
    return _mark_inconsistent(session, store, table.broker, tool_call_id=checked, name=name)


def _continue_waiting(
    session: Session,
    table: ToolTable,
    store: SessionStore,
    *,
    current: dict[str, object],
    name: str,
    argument: str,
    approval_id: str | None,
) -> dict[str, object]:
    checked = str(current["tool_call_id"])
    stored_id = current.get("approval_id")
    if not isinstance(stored_id, str) or not stored_id:
        return _mark_inconsistent(session, store, table.broker, tool_call_id=checked, name=name)
    if approval_id is not None and approval_id != stored_id:
        _trace(session, type="tool", name=name, status="approval_mismatch", preview=_preview(argument))
        _persist(session, store, table.broker)
        return _stopped("approval_mismatch")
    if not table.broker.has(stored_id):
        return _mark_inconsistent(session, store, table.broker, tool_call_id=checked, name=name)
    snapshot = table.broker.get(stored_id)
    if snapshot.cwd != table.cwd:
        # 目录变了不能沿用这条批准，也不能把它否决掉，原目录以后仍要能继续。
        _trace(session, type="tool", name=name, status="approval_mismatch", preview=_preview(argument))
        _persist(session, store, table.broker)
        return _stopped("approval_mismatch")
    if not _records_agree(snapshot, current, argument=argument, cwd=table.cwd, name=name):
        return _mark_inconsistent(session, store, table.broker, tool_call_id=checked, name=name)
    if snapshot.status is ApprovalStatus.PENDING:
        saved = current.get("result")
        result = saved if isinstance(saved, dict) else _approval_result(stored_id, "approval_required")
        _trace(session, type="tool", name=name, status="waiting_approval", preview=_preview(argument))
        _persist(session, store, table.broker)
        return _outcome("waiting_approval", result, executed=False)
    if snapshot.status is ApprovalStatus.USER_REJECTED:
        return _align_terminal(
            session,
            store,
            table.broker,
            tool_call_id=checked,
            name=name,
            argument=argument,
            phase="rejected",
            approval_id=stored_id,
            error="approval_rejected",
            approval_status="user_rejected",
        )
    if snapshot.status is ApprovalStatus.DENIED:
        return _align_terminal(
            session,
            store,
            table.broker,
            tool_call_id=checked,
            name=name,
            argument=argument,
            phase="denied",
            approval_id=stored_id,
            error=snapshot.error or "denied",
            approval_status="denied",
        )
    if snapshot.status is not ApprovalStatus.USER_APPROVED:
        # 已执行、已失败或复核中的批准，不能在等待相上自动再跑。
        return _mark_inconsistent(session, store, table.broker, tool_call_id=checked, name=name)
    if approval_id != stored_id:
        _trace(session, type="tool", name=name, status="approval_id_required", preview=_preview(argument))
        _persist(session, store, table.broker)
        return _stopped("approval_id_required")
    # 先落盘 executing。这一拍之后如果进程没了，就不能凭“已经同意”再跑一次。
    session.update_checkpoint(checked, phase="executing", result=None, approval_id=stored_id)
    _persist(session, store, table.broker)
    result = table.call(name, argument=argument, approval_id=stored_id, tool_call_id=checked)
    return _commit_tool_result(
        session,
        table,
        store,
        tool_call_id=checked,
        name=name,
        argument=argument,
        result=result,
    )


def _commit_tool_result(
    session: Session,
    table: ToolTable,
    store: SessionStore,
    *,
    tool_call_id: str,
    name: str,
    argument: str,
    result: dict[str, object],
) -> dict[str, object]:
    phase = _phase_for_result(result)
    if phase == "resume_needs_review":
        return _mark_inconsistent(session, store, table.broker, tool_call_id=tool_call_id, name=name)
    raw_id = result.get("approval_id")
    approval_id = raw_id if isinstance(raw_id, str) and raw_id else None
    if approval_id is None:
        if phase != "failed":
            return _mark_inconsistent(session, store, table.broker, tool_call_id=tool_call_id, name=name)
        stored = _redact_result(result)
        session.update_checkpoint(tool_call_id, phase="failed", result=stored)
        _trace(session, type="tool", name=name, status="failed", preview=_preview(argument))
        _persist(session, store, table.broker)
        return _outcome("failed", stored, executed=False)
    if not table.broker.has(approval_id):
        return _mark_inconsistent(session, store, table.broker, tool_call_id=tool_call_id, name=name)
    snapshot = table.broker.get(approval_id)
    if snapshot.status is not _EXPECTED_APPROVAL[phase]:
        return _mark_inconsistent(session, store, table.broker, tool_call_id=tool_call_id, name=name)
    if not _records_agree(snapshot, _bound_view(session, tool_call_id, snapshot), argument=argument, cwd=table.cwd, name=name):
        return _mark_inconsistent(session, store, table.broker, tool_call_id=tool_call_id, name=name)
    if phase == "completed" and result.get("executed") is not True:
        return _mark_inconsistent(session, store, table.broker, tool_call_id=tool_call_id, name=name)
    stored = _redact_result(result)
    session.update_checkpoint(
        tool_call_id,
        phase=phase,
        result=stored,
        approval_id=approval_id,
        policy_digest=snapshot.policy_digest,
    )
    _trace(session, type="tool", name=name, status=phase, preview=_preview(argument))
    _persist(session, store, table.broker)
    executed_now = phase == "completed" and result.get("executed") is True
    return _outcome(phase, stored, executed=executed_now)


def _bound_view(session: Session, tool_call_id: str, snapshot: ApprovalSnapshot) -> dict[str, object]:
    """Use the checkpoint binding when it exists, otherwise the approval just created."""
    current = session.checkpoint_for(tool_call_id)
    if current is not None and current.get("argument_hash"):
        view = dict(current)
        view["approval_id"] = snapshot.approval_id
        return view
    return {
        "tool_call_id": tool_call_id,
        "name": snapshot.tool_name or "run_command",
        "argument_hash": snapshot.argument_hash,
        "approval_id": snapshot.approval_id,
        "policy_digest": snapshot.policy_digest,
    }


def _return_terminal(
    session: Session,
    table: ToolTable,
    store: SessionStore,
    *,
    current: dict[str, object],
    name: str,
    argument: str,
) -> dict[str, object]:
    phase = str(current.get("phase") or "")
    if not _saved_approval_matches(table.broker, current, argument=argument, name=name):
        return _mark_inconsistent(
            session,
            store,
            table.broker,
            tool_call_id=str(current["tool_call_id"]),
            name=name,
        )
    return _replay_saved(session, store, table.broker, current=current, name=name, stop_reason=phase)


def _replay_completed(
    session: Session,
    table: ToolTable,
    store: SessionStore,
    *,
    current: dict[str, object],
    name: str,
    argument: str,
) -> dict[str, object]:
    if not _saved_approval_matches(table.broker, current, argument=argument, name=name):
        return _mark_inconsistent(
            session,
            store,
            table.broker,
            tool_call_id=str(current["tool_call_id"]),
            name=name,
        )
    snapshot = _snapshot_for(table.broker, current)
    if snapshot is None or snapshot.status is not ApprovalStatus.EXECUTED:
        return _mark_inconsistent(
            session,
            store,
            table.broker,
            tool_call_id=str(current["tool_call_id"]),
            name=name,
        )
    return _replay_saved(session, store, table.broker, current=current, name=name, stop_reason="replayed")


def _saved_approval_matches(
    broker: ApprovalBroker,
    current: dict[str, object],
    *,
    argument: str,
    name: str,
) -> bool:
    snapshot = _snapshot_for(broker, current)
    if snapshot is None:
        return current.get("approval_id") in {None, ""}
    return _records_agree(snapshot, current, argument=argument, cwd=snapshot.cwd, name=name)


def _replay_saved(
    session: Session,
    store: SessionStore,
    broker: ApprovalBroker,
    *,
    current: dict[str, object],
    name: str,
    stop_reason: str,
) -> dict[str, object]:
    saved = current.get("result")
    result = saved if isinstance(saved, dict) else {"ok": False, "error": stop_reason, "executed": False}
    preview = _preview(result)
    trace_type = "replay" if stop_reason == "replayed" else "tool"
    _trace(session, type=trace_type, name=name, status=stop_reason, preview=preview)
    _persist(session, store, broker)
    return _outcome(stop_reason, result, executed=False)


def _align_terminal(
    session: Session,
    store: SessionStore,
    broker: ApprovalBroker,
    *,
    tool_call_id: str,
    name: str,
    argument: str,
    phase: str,
    approval_id: str,
    error: str,
    approval_status: str,
) -> dict[str, object]:
    recorded = {
        "ok": False,
        "error": error,
        "name": name,
        "approval_id": approval_id,
        "approval_status": approval_status,
        "executed": False,
    }
    session.update_checkpoint(tool_call_id, phase=phase, result=recorded, approval_id=approval_id)
    _trace(session, type="tool", name=name, status=phase, preview=_preview(argument))
    _persist(session, store, broker)
    return _outcome(phase, recorded, executed=False)


def _run_plain(
    session: Session,
    table: ToolTable,
    store: SessionStore,
    *,
    name: str,
    argument: str,
) -> dict[str, object]:
    result = table.call(name, argument=argument)
    _trace(session, type="tool", name=name, status="completed", preview=_preview(argument))
    _persist(session, store, table.broker)
    return _outcome("completed", result, executed=result.get("executed") is True)


def _stored_disagreement(broker: ApprovalBroker, current: dict[str, object]) -> bool:
    """True when the saved approval and the checkpoint cannot be the same call."""
    phase = str(current.get("phase") or "")
    approval_id = current.get("approval_id")
    if not isinstance(approval_id, str) or approval_id == "":
        return phase in {"waiting_approval", "completed", "rejected", "denied"}
    if not broker.has(approval_id):
        return True
    snapshot = broker.get(approval_id)
    if snapshot.argument_hash != str(current.get("argument_hash") or ""):
        return True
    if snapshot.argument_hash != argument_digest(snapshot.command):
        return True
    if snapshot.tool_call_id != current.get("tool_call_id"):
        return True
    if snapshot.tool_name and snapshot.tool_name != current.get("name"):
        return True
    stored_policy = str(current.get("policy_digest") or "")
    if stored_policy and snapshot.policy_digest != stored_policy:
        return True
    if phase == "completed" and snapshot.status is not ApprovalStatus.EXECUTED:
        return True
    if phase == "rejected" and snapshot.status is not ApprovalStatus.USER_REJECTED:
        return True
    if phase == "denied" and snapshot.status is not ApprovalStatus.DENIED:
        return True
    if phase == "failed" and snapshot.status is not ApprovalStatus.FAILED:
        return True
    if phase == "waiting_approval" and snapshot.status not in {
        ApprovalStatus.PENDING,
        ApprovalStatus.USER_APPROVED,
        ApprovalStatus.USER_REJECTED,
        ApprovalStatus.DENIED,
    }:
        return True
    return False


def _records_agree(
    snapshot: ApprovalSnapshot,
    current: dict[str, object],
    *,
    argument: str,
    cwd: str,
    name: str,
) -> bool:
    if snapshot.approval_id != current.get("approval_id") and current.get("approval_id") not in {None, ""}:
        return False
    if snapshot.command != argument:
        return False
    if snapshot.cwd != cwd:
        return False
    if snapshot.argument_hash != str(current.get("argument_hash") or ""):
        return False
    if snapshot.argument_hash != argument_digest(argument):
        return False
    stored_policy = str(current.get("policy_digest") or "")
    if stored_policy and snapshot.policy_digest != stored_policy:
        return False
    if snapshot.tool_call_id and snapshot.tool_call_id != current.get("tool_call_id"):
        return False
    if snapshot.tool_name and snapshot.tool_name != name and snapshot.tool_name != current.get("name"):
        return False
    return True


def _snapshot_for(broker: ApprovalBroker, current: dict[str, object]) -> ApprovalSnapshot | None:
    approval_id = current.get("approval_id")
    if not isinstance(approval_id, str) or not approval_id or not broker.has(approval_id):
        return None
    return broker.get(approval_id)


def _phase_for_result(result: dict[str, object]) -> str:
    error = result.get("error")
    approval_status = result.get("approval_status")
    if error == "approval_closed":
        return "resume_needs_review"
    if error == "approval_required":
        return "waiting_approval"
    if error == "approval_rejected":
        return "rejected"
    if error in _POLICY_DENIALS or approval_status == "denied":
        return "denied"
    if approval_status == "failed":
        return "failed"
    if result.get("ok") is True and result.get("executed") is True:
        return "completed"
    return "failed"


def _approval_result(approval_id: str, error: str) -> dict[str, object]:
    return {
        "ok": False,
        "error": error,
        "name": "run_command",
        "approval_id": approval_id,
        "executed": False,
    }


def _mark_inconsistent(
    session: Session,
    store: SessionStore,
    broker: ApprovalBroker,
    *,
    tool_call_id: str,
    name: str,
) -> dict[str, object]:
    current = session.checkpoint_for(tool_call_id)
    if current is not None and current.get("phase") != "resume_needs_review":
        session.update_checkpoint(tool_call_id, phase="resume_needs_review", result=None)
    _trace(session, type="review", name=name, status="resume_needs_review", preview="")
    _persist(session, store, broker)
    return {"ok": False, "stop_reason": "resume_needs_review", "executed": False}


def _stop_review(session: Session, store: SessionStore, broker: ApprovalBroker, *, name: str) -> dict[str, object]:
    _trace(session, type="resume", name=name, status="resume_needs_review", preview="")
    _persist(session, store, broker)
    return {"ok": False, "stop_reason": "resume_needs_review", "executed": False}


def _hydrate(session: Session, broker: ApprovalBroker) -> None:
    broker.load_missing(session.approvals)


def _persist(session: Session, store: SessionStore, broker: ApprovalBroker) -> None:
    session.approvals = broker.export_records()
    store.save(session)


def _outcome(stop_reason: str, result: dict[str, object], *, executed: bool) -> dict[str, object]:
    return {
        "ok": result.get("ok") is True,
        "stop_reason": stop_reason,
        "result": result,
        "executed": executed,
    }


def _stopped(error: str) -> dict[str, object]:
    return _outcome(error, {"ok": False, "error": error, "executed": False}, executed=False)


def _saved_stop(phase: str) -> str:
    if phase == "completed":
        return "replayed"
    return phase


def _trace(session: Session, *, type: str, name: str, status: str, preview: str) -> None:
    session.trace.append(
        {
            "trace_id": session.trace_id,
            "session_id": session.session_id,
            "type": type,
            "name": name,
            "status": status,
            "preview": preview,
        }
    )


def _redact_result(result: dict[str, object]) -> dict[str, object]:
    cleaned: dict[str, object] = {}
    for key, value in result.items():
        if isinstance(value, str):
            cleaned[key] = _preview(value)
        else:
            cleaned[key] = value
    return cleaned


def _preview(value: object) -> str:
    if isinstance(value, str):
        text = value
    else:
        text = json.dumps(value, ensure_ascii=False, default=str)
    text = re.sub(r"password=\S*", "password=[redacted]", text, flags=re.IGNORECASE)
    text = re.sub(r"sk-\S*", "sk-[redacted]", text)
    if len(text) <= PREVIEW_CHARS:
        return text
    return text[:PREVIEW_CHARS] + "\n...[truncated]"


def _require_tool_call_id(value: str) -> str:
    if _TOOL_CALL_ID.fullmatch(value) is None:
        raise StateError("invalid_tool_call_id")
    return value
