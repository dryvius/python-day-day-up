# 学习路线：Project 10 · 有副作用的调用先记下意图再执行。
# 恢复时如果意图还开着，就停下来等人，不调用工具。
# 已经完成的调用只重放结果，不把命令再追加进 executed。
# trace 只留截断预览，不抄整段对话，也不留下密钥。
# 这里没有任务队列，也没有后台 worker。

"""Replay finished tool calls and stop when an intent has no result."""

from __future__ import annotations

import json
import re
from uuid import uuid4

from agent_platform.errors import StateError
from agent_platform.session import Session, SessionStore
from agent_platform.tools import ToolTable

PREVIEW_CHARS = 80
_TOOL_CALL_ID = re.compile(r"[A-Za-z0-9_-]{1,64}")
_SIDE_EFFECTS = {"run_command"}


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
    """Run one tool, or stop/replay from the checkpoint already on disk."""
    checked = _require_tool_call_id(tool_call_id)
    if not session.trace_id:
        session.trace_id = f"trc_{uuid4().hex}"
    if session.open_intent() is not None:
        # 没做完的副作用不能在恢复时悄悄再做一次。
        _trace(session, type="resume", name=name, status="resume_needs_review", preview="")
        store.save(session)
        return {"ok": False, "stop_reason": "resume_needs_review", "executed": False}
    completed = session.completed_result(checked)
    if completed is not None:
        _trace(session, type="replay", name=name, status="replayed", preview=_preview(completed))
        store.save(session)
        return {"ok": True, "stop_reason": "replayed", "result": completed, "executed": False}
    if name in _SIDE_EFFECTS:
        session.begin_intent(checked, name, {"argument": _preview(argument)})
        store.save(session)
    result = table.call(name, argument=argument, approval_id=approval_id)
    if name in _SIDE_EFFECTS:
        session.complete_checkpoint(checked, name, {"argument": _preview(argument)}, _redact_result(result))
    _trace(session, type="tool", name=name, status="completed", preview=_preview(argument))
    store.save(session)
    return {
        "ok": result.get("ok") is True,
        "stop_reason": "completed",
        "result": result,
        "executed": result.get("executed") is True,
    }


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
