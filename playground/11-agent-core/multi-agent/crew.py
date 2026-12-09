# 学习路线：模块 11 · 多 Agent 的最小流水线（离线，无网络）。
# 监督者按研究 → 写作 → 审阅转发。审阅不通过就退回写作，有轮数和转发次数上限。
# 这是同一个进程里的函数调用，不是 A2A，也不是某一版官方 Agent 协议。
# 消息里的工具名单只是声明。角色权限表不通过，任务就拒绝，不会执行。

"""Offline research, draft, and review pipeline."""

from __future__ import annotations

import json
import time
from typing import Callable

NOTES = (
    {"id": "n1", "text": "Token budget is the window limit."},
    {"id": "n2", "text": "Citations must come from the notes that were opened."},
)
REFUSAL = "价格不在已打开的笔记里。"
# 审阅者只能判断，写作者只能起草，研究者只能读笔记。
ROLE_TOOLS = {
    "researcher": frozenset({"read_notes"}),
    "writer": frozenset({"draft"}),
    "reviewer": frozenset({"judge"}),
}


def research_notes(question: str) -> dict[str, object]:
    """Return notes whose subject is actually present in the question."""
    folded = question.lower()
    found = [dict(note) for note in NOTES if _subject(note["text"]) in folded]
    return {"ok": True, "findings": found}


def write_draft(question: str, findings: list[dict[str, str]], revision: int) -> str:
    """First draft may invent a price. A later revision must refuse it."""
    lines = [item["text"] for item in findings]
    if "价格" in question:
        lines.append("价格是 10 美元。" if revision == 0 else REFUSAL)
    if not lines:
        return "笔记里没有可引用的内容。"
    return "\n".join(lines)


def review_draft(draft: str, findings: list[dict[str, str]]) -> dict[str, object]:
    """Reject any sentence that is not a finding and not the explicit refusal."""
    allowed = {item["text"].rstrip(".") for item in findings}
    allowed.add(REFUSAL.rstrip("。"))
    allowed.add("笔记里没有可引用的内容")
    for piece in _pieces(draft):
        if piece.rstrip("。").rstrip(".") not in allowed:
            return {"ok": True, "accepted": False, "reason": "unsupported"}
    return {"ok": True, "accepted": True, "reason": ""}


def deliver(message: dict[str, object]) -> dict[str, object]:
    """Accept one task.request. Unknown types and extra tools are rejected."""
    if message.get("type") != "task.request":
        return _result(message, status="rejected", error="unknown_type")
    role = str(message.get("to") or "")
    allowed = ROLE_TOOLS.get(role)
    if allowed is None:
        return _result(message, status="rejected", error="unknown_role")
    constraints = message.get("constraints")
    requested = constraints.get("tools") if isinstance(constraints, dict) else []
    if not isinstance(requested, list) or not set(requested) <= allowed:
        return _result(message, status="rejected", error="unauthorized")
    return _result(message, status="completed", error="")


def run_single(question: str) -> dict[str, object]:
    """One writer with no reviewer. A requested price is invented."""
    started = time.perf_counter()
    findings = _findings(research_notes(question))
    draft = write_draft(question, findings, revision=0)
    messages = [_request("supervisor", "writer", "draft", 1)]
    return _report(
        mode="single",
        status="completed",
        draft=draft,
        findings=findings,
        messages=messages,
        started=started,
        grounded=_is_grounded(draft, findings),
    )


def run_pipeline(
    question: str,
    *,
    max_revisions: int = 1,
    deadline_s: float = 30.0,
    max_handoffs: int = 8,
    research_fn: Callable[[str], dict[str, object]] | None = None,
) -> dict[str, object]:
    """Sequential crew. Each role waits for the previous result."""
    started = time.perf_counter()
    researcher = research_fn or research_notes
    messages: list[dict[str, object]] = []
    findings: list[dict[str, str]] = []
    draft = ""
    status = "completed"
    handoffs = 0

    def room_for(role: str, tool: str) -> bool:
        nonlocal handoffs, status
        if time.perf_counter() - started >= deadline_s:
            status = "deadline"
            return False
        if handoffs >= max_handoffs:
            status = "handoff_limited"
            return False
        handoffs += 1
        request = _request("supervisor", role, tool, handoffs)
        messages.append(request)
        gate = deliver(request)
        messages.append(gate)
        if gate["status"] != "completed":
            status = "rejected"
            return False
        return True

    if not room_for("researcher", "read_notes"):
        return _report("multi", status, draft, findings, messages, started, False)
    first = researcher(question)
    if not first.get("ok"):
        # 短暂失败只重试一次。第二次仍失败就停，不再把空笔记当成研究结果。
        if first.get("error") == "transient" and room_for("researcher", "read_notes"):
            first = researcher(question)
        if not first.get("ok"):
            return _report("multi", "failed", draft, findings, messages, started, False)
    findings = _findings(first)
    revision = 0
    while True:
        if not room_for("writer", "draft"):
            break
        draft = write_draft(question, findings, revision)
        if not room_for("reviewer", "judge"):
            break
        verdict = review_draft(draft, findings)
        if verdict["accepted"]:
            status = "completed"
            break
        if revision >= max_revisions:
            status = "revision_limited"
            break
        revision += 1
    return _report(
        "multi",
        status,
        draft,
        findings,
        messages,
        started,
        _is_grounded(draft, findings) and status == "completed",
    )


def compare(question: str) -> dict[str, object]:
    """Same question, two organizations. More handoffs is not automatically better."""
    return {"single": run_single(question), "multi": run_pipeline(question)}


def _subject(text: str) -> str:
    return text.lower().split(" is ")[0]


def _findings(payload: dict[str, object]) -> list[dict[str, str]]:
    found = payload.get("findings")
    if not isinstance(found, list):
        return []
    return [item for item in found if isinstance(item, dict)]


def _pieces(draft: str) -> list[str]:
    normalized = draft.replace("。", "\n")
    return [chunk.strip() for chunk in normalized.splitlines() if chunk.strip()]


def _is_grounded(draft: str, findings: list[dict[str, str]]) -> bool:
    return bool(draft) and review_draft(draft, findings)["accepted"] is True


def _request(sender: str, role: str, tool: str, number: int) -> dict[str, object]:
    return {
        "message_id": f"msg_{number}",
        "type": "task.request",
        "from": sender,
        "to": role,
        "task_id": "task_1",
        "constraints": {"tools": [tool]},
    }


def _result(message: dict[str, object], *, status: str, error: str) -> dict[str, object]:
    return {
        "type": "task.result",
        "in_reply_to": str(message.get("message_id") or ""),
        "status": status,
        "error": error,
    }


def _report(
    mode: str,
    status: str,
    draft: str,
    findings: list[dict[str, str]],
    messages: list[dict[str, object]],
    started: float,
    grounded: bool,
) -> dict[str, object]:
    chars = len(json.dumps(messages, ensure_ascii=False))
    return {
        "mode": mode,
        "status": status,
        "draft": draft,
        "findings": findings,
        "messages": messages,
        "handoffs": sum(1 for item in messages if item.get("type") == "task.request"),
        "grounded": grounded,
        "elapsed_ms": int((time.perf_counter() - started) * 1000),
        "usage": {"total_tokens": chars // 4, "estimated": True},
    }
