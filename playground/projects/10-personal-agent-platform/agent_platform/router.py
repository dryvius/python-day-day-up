# 学习路线：Project 10 · 路由器只按名字把调用交给 run_tool()。
# 它不自己批准，也不调用 ToolTable.call()。策略仍在原有工具表里。
# run_command 未获批准时，run_tool() 停在等待，不会把命令写进 executed。

"""Dispatch a tool name through the existing checkpoint path."""

from __future__ import annotations

from agent_platform.checkpoint import run_tool
from agent_platform.session import Session, SessionStore
from agent_platform.tools import ToolTable


class ToolRouter:
    """One name in, one run_tool() call out."""

    def dispatch(
        self,
        session: Session,
        table: ToolTable,
        store: SessionStore,
        *,
        tool_call_id: str,
        name: str,
        argument: str,
        approval_id: str | None = None,
    ) -> dict[str, object]:
        return run_tool(
            session,
            table,
            store,
            tool_call_id=tool_call_id,
            name=name,
            argument=argument,
            approval_id=approval_id,
        )
