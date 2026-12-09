# 这个文件在学：一次编程助手运行怎样留下可追踪的事件，旧字段保留，新字段只追加。
# 预览会被截断，避免把整段提示词、工具输出或文件正文抄进日志。
# 它不决定助手下一步做什么，也不执行工具或批准命令。
# 如果用量来自 Fake，这里只是原样抄下“这是估算”，并不把它变成账单。

"""Trace events for one coding-agent run.

Old keys stay on every event. New keys are additive. Previews are truncated so
prompts, tool output, and file text are not copied into the log.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any
from uuid import uuid4

PREVIEW_CHARS = 200


# 给一整次运行一个追踪编号，后面的事件都挂在它下面。
def new_trace_id() -> str:
    return f"trc_{uuid4().hex}"


# 给单条事件一个编号，方便在日志里指出“就是这一步”。
def new_event_id() -> str:
    return f"evt_{uuid4().hex}"


# 把任意输入收成短文本。超过上限就截断，日志里不保留全文。
def preview(value: object, limit: int = PREVIEW_CHARS) -> str:
    if value is None:
        return ""
    if isinstance(value, str):
        text = value
    else:
        text = json.dumps(value, ensure_ascii=False, default=str)
    if len(text) <= limit:
        return text
    return text[:limit] + "\n...[truncated]"


# 从模型元数据里抽出用量。没有元数据就返回空，而不是编一个零。
def usage_from_meta(meta: object) -> dict[str, Any] | None:
    usage = getattr(meta, "usage", None)
    if usage is None:
        return None
    return {
        "provider": getattr(meta, "provider", ""),
        "model": getattr(meta, "model", ""),
        "input_tokens": usage.input_tokens,
        "output_tokens": usage.output_tokens,
        "total_tokens": usage.total_tokens,
        "estimated": usage.estimated,
        "latency_ms": getattr(meta, "latency_ms", 0),
        "attempts": getattr(meta, "attempts", 0),
    }


# 组装一条轨迹事件。调用方传入的长内容只会以预览形式留下。
def make_event(
    *,
    trace_id: str,
    run_id: str,
    session_id: str,
    step: int,
    type: str,
    name: str,
    ok: bool,
    error_class: object,
    status: str,
    duration_ms: int = 0,
    inputs: object = None,
    outputs: object = None,
    error: object = None,
    extra: dict[str, Any] | None = None,
) -> dict[str, Any]:
    if error is None and isinstance(error_class, str):
        error = error_class
    event: dict[str, Any] = {
        "trace_id": trace_id,
        "event_id": new_event_id(),
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "run_id": run_id,
        "session_id": session_id,
        "step": step,
        "type": type,
        "name": name,
        "ok": ok,
        "error_class": error_class,
        "status": status,
        "duration_ms": duration_ms,
        "input_preview": preview(inputs),
        "output_preview": preview(outputs),
        "error": error,
    }
    if extra:
        event.update(extra)
    return event
