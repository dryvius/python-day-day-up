# 把 SSE（服务器推送事件）的文本格式封装起来，业务代码只提供事件名和数据。
# 这里发送的是已经生成完的回复切片，真正的模型增量不在这个文件里拼接。
# 心跳是一行注释，用来在长时间没有内容时保持连接，浏览器会忽略它。
# 每条事件以空行结束，这是协议要求，少了这个空行客户端不会认为事件已经完整。
"""SSE framing helpers.

This transport layer emits already-completed assistant text. Provider-specific
delta and tool-call assembly belongs in the provider adapter, not here.
"""

import json


# 编一条 SSE。JSON 里如果有换行，必须拆成多行 data:，否则会破坏事件边界。
def sse_event(event: str, data: object, *, event_id: str | None = None) -> bytes:
    """Encode one standards-compatible SSE event."""

    lines: list[str] = []
    if event_id is not None:
        lines.append(f"id: {event_id}")
    lines.append(f"event: {event}")
    payload = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    # 空数据也要有一行 data:，否则这条事件没有数据字段。末尾两个换行表示事件结束。
    lines.extend(f"data: {line}" for line in payload.splitlines() or [""])
    return ("\n".join(lines) + "\n\n").encode()


# 以冒号开头的是 SSE 注释。用它做心跳，客户端不会把它当成一条聊天内容。
def sse_heartbeat() -> bytes:
    """Encode a comment heartbeat ignored by EventSource clients."""

    return b": heartbeat\n\n"
