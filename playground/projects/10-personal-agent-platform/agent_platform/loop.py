# 学习路线：Project 10 · 有界运行循环，并能在批准后用原来的调用继续。
# 步数、工具次数、活跃时间和输出长度由循环检查。到点后不再叫下一次模型或工具。
# 同步调用停不下来：超时只在下一次调用前生效，不能说正在跑的那一步会被打断。
# 等人批准的时间不计入活跃时间，也不保存单调时钟的绝对时间戳。
# 循环不调用 approve()，也不调用 ToolTable.call()。命令只从批准记录里取回。
# run_command 不启动进程。executed 里的字符串不是沙箱。这不是恰好一次。

"""Bounded agent loop with approval pause and resume."""

from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import dataclass, field
from uuid import uuid4

from agent_platform.context import ContextBuilder
from agent_platform.errors import ConfigurationError, ProviderError, StateError
from agent_platform.llm import AssistantMessage, ModelProvider
from agent_platform.memory import KnowledgeNote, LongTermMemory, WorkingMemory
from agent_platform.router import ToolRouter
from agent_platform.session import RuntimeState, Session, SessionStore
from agent_platform.tools import ToolTable

_TRUNCATED = "\n...[truncated]"
_POLICY_DENIALS = {"dangerous_command", "command_not_allowlisted", "approval_mismatch"}
_TOOL_CALL_ID_CHARS = set("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789_-")


@dataclass
class RunResult:
    stop_reason: str
    content: str
    error: str | None = None
    approval_id: str | None = None
    tool_call_ids: list[str] = field(default_factory=list)
    observations: list[str] = field(default_factory=list)
    trace_id: str = ""


class AgentLoop:
    """Ask the provider, route at most one tool, then observe. Budgets stop the next call."""

    def __init__(
        self,
        *,
        provider: ModelProvider,
        table: ToolTable,
        store: SessionStore,
        long_term: LongTermMemory | None = None,
        knowledge: list[KnowledgeNote] | None = None,
        history_window: int = 4,
        max_context_chars: int = 4000,
        max_steps: int = 4,
        max_tool_calls: int = 4,
        timeout_s: float = 30.0,
        max_output_chars: int = 2000,
        clock: Callable[[], float] | None = None,
    ) -> None:
        if max_steps < 1 or max_tool_calls < 0 or timeout_s <= 0 or max_output_chars < 1:
            raise ConfigurationError("invalid_budget")
        self.provider = provider
        self.table = table
        self.store = store
        self.long_term = long_term if long_term is not None else LongTermMemory()
        self.knowledge = list(knowledge or [])
        self.builder = ContextBuilder(history_window=history_window, max_context_chars=max_context_chars)
        self.router = ToolRouter()
        self.working = WorkingMemory(goal="")
        self.max_steps = max_steps
        self.max_tool_calls = max_tool_calls
        self.timeout_s = timeout_s
        self.max_output_chars = max_output_chars
        self._clock = time.monotonic if clock is None else clock
        self._segment_start = 0.0
        self._last_now: float | None = None

    def run(self, session: Session, question: str) -> RunResult:
        """Start a task, or return the paused approval without asking the model again."""
        if not isinstance(question, str) or question == "":
            raise StateError("empty_turn")
        self._ensure_trace(session)
        if session.open_intent() is not None:
            self._event(session, type="resume", name="open_intent", status="resume_needs_review", preview="")
            self.store.save(session)
            return self._result(session, "resume_needs_review", "", error="resume_needs_review")
        waiting = _waiting_checkpoint(session)
        if waiting is not None:
            return self._paused_result(session, waiting)
        self._begin_segment()
        session.add_turn("user", question)
        session.runtime = RuntimeState(goal=question, status="running")
        self.working.goal = question
        return self._drive(session)

    def continue_approval(self, session: Session, tool_call_id: str, approval_id: str) -> RunResult:
        """Resume one saved call. The provider is not asked to invent the command."""
        self._ensure_trace(session)
        if session.open_intent() is not None:
            self._event(session, type="resume", name="open_intent", status="resume_needs_review", preview="")
            self.store.save(session)
            return self._result(session, "resume_needs_review", "", error="resume_needs_review")
        current = session.checkpoint_for(tool_call_id)
        if current is None or current.get("phase") != "waiting_approval":
            return self._closed(session, "approval_closed")
        if current.get("approval_id") != approval_id:
            return self._closed(session, "unknown_approval")
        self.table.broker.load_missing(session.approvals)
        if not self.table.broker.has(approval_id):
            return self._closed(session, "unknown_approval")
        snapshot = self.table.broker.get(approval_id)
        argument = snapshot.command
        name = snapshot.tool_name or str(current.get("name") or "")
        self.working.goal = session.runtime.goal
        self._begin_segment()
        if self._over_time(session):
            return self._finish(session, "timeout", error="timeout")
        if session.runtime.tool_calls_used >= self.max_tool_calls:
            return self._finish(session, "max_tool_calls_exceeded", error="max_tool_calls_exceeded")
        session.runtime.tool_calls_used += 1
        session.runtime.status = "running"
        outcome = self.router.dispatch(
            session,
            self.table,
            self.store,
            tool_call_id=tool_call_id,
            name=name,
            argument=argument,
            approval_id=approval_id,
        )
        reason = _stop_for(outcome)
        if reason == "approval_required":
            return self._pause(session, tool_call_id, _approval_id(outcome), _detail(outcome, reason))
        if reason != "continue":
            session.runtime.status = "stopped"
            session.runtime.paused_tool_call_id = ""
            self._event(
                session,
                type="observation",
                name=name,
                status=reason,
                preview=_observation_text(outcome, argument),
                tool_call_id=tool_call_id,
            )
            return self._finish(session, reason, error=_detail(outcome, reason), approval_id=approval_id)
        observed = _limit(_observation_text(outcome, argument), self.max_output_chars)
        self._remember(session, tool_call_id, name, argument, observed)
        session.runtime.paused_tool_call_id = ""
        self.store.save(session)
        if session.runtime.steps_used >= self.max_steps:
            return self._finish(session, "max_steps_exceeded", error="max_steps_exceeded", approval_id=approval_id)
        if self._over_time(session):
            return self._finish(session, "timeout", error="timeout", approval_id=approval_id)
        return self._drive(session)

    def _drive(self, session: Session) -> RunResult:
        while True:
            if self._over_time(session):
                return self._finish(session, "timeout", error="timeout")
            # max_steps 只数模型补全。最后一次补全仍可调用工具，但工具还要过次数和超时。
            # 工具返回后若没有最终回答，下一次补全不再发生，停因是 max_steps_exceeded。
            if session.runtime.steps_used >= self.max_steps:
                return self._finish(session, "max_steps_exceeded", error="max_steps_exceeded")
            session.runtime.steps_used += 1
            messages = self.builder.build(
                session=session,
                working=self.working,
                long_term=self.long_term,
                knowledge=self.knowledge,
                question=session.runtime.goal,
                observations=list(session.runtime.observations),
            )
            try:
                message = self.provider.complete(messages)
            except ProviderError:
                # 工具若已经成功，检查点保持 completed。这里只停下这次补全，不自动重跑工具。
                session.runtime.status = "stopped"
                self._event(session, type="llm", name="complete", status="failed", preview="provider_error")
                self._freeze(session)
                self.store.save(session)
                raise
            if message.kind == "final":
                content = _limit(message.content, self.max_output_chars)
                session.add_turn("assistant", content)
                session.runtime.status = "completed"
                session.runtime.paused_tool_call_id = ""
                self._event(session, type="llm", name="final", status="completed", preview=content)
                self._freeze(session)
                self.store.save(session)
                return self._result(session, "completed", content)
            refusal = self._illegal(message)
            if refusal is not None:
                return self._finish(session, "failed", error=refusal)
            call = message.tool_call
            assert call is not None
            if self._over_time(session):
                return self._finish(session, "timeout", error="timeout")
            if session.runtime.tool_calls_used >= self.max_tool_calls:
                return self._finish(session, "max_tool_calls_exceeded", error="max_tool_calls_exceeded")
            session.runtime.tool_calls_used += 1
            self._event(
                session,
                type="llm",
                name=call.name,
                status="tool_call",
                preview=call.argument,
                tool_call_id=call.tool_call_id,
            )
            outcome = self.router.dispatch(
                session,
                self.table,
                self.store,
                tool_call_id=call.tool_call_id,
                name=call.name,
                argument=call.argument,
            )
            reason = _stop_for(outcome)
            observed = _limit(_observation_text(outcome, call.argument), self.max_output_chars)
            self._event(
                session,
                type="observation",
                name=call.name,
                status=str(outcome.get("stop_reason") or ""),
                preview=observed,
                tool_call_id=call.tool_call_id,
            )
            if reason == "approval_required":
                return self._pause(session, call.tool_call_id, _approval_id(outcome), _detail(outcome, reason))
            if reason != "continue":
                session.runtime.status = "stopped"
                return self._finish(session, reason, error=_detail(outcome, reason), approval_id=_approval_id(outcome))
            self._remember(session, call.tool_call_id, call.name, call.argument, observed)
            self.store.save(session)

    def _pause(self, session: Session, tool_call_id: str, approval_id: str | None, error: str) -> RunResult:
        session.runtime.status = "waiting_approval"
        session.runtime.paused_tool_call_id = tool_call_id
        self._event(session, type="agent", name="stop", status="approval_required", preview="approval_required")
        self._freeze(session)
        self.store.save(session)
        return self._result(session, "approval_required", "", error=error, approval_id=approval_id)

    def _paused_result(self, session: Session, waiting: dict[str, object]) -> RunResult:
        approval = waiting.get("approval_id")
        approval_id = approval if isinstance(approval, str) and approval else None
        tool_call_id = str(waiting.get("tool_call_id") or "")
        self._event(
            session,
            type="agent",
            name="stop",
            status="approval_required",
            preview=session.runtime.goal,
            tool_call_id=tool_call_id,
        )
        self.store.save(session)
        return self._result(session, "approval_required", "", error="approval_required", approval_id=approval_id)

    def _closed(self, session: Session, error: str) -> RunResult:
        self._event(session, type="agent", name="stop", status="denied", preview=error)
        self.store.save(session)
        return self._result(session, "denied", "", error=error)

    def _finish(
        self,
        session: Session,
        reason: str,
        *,
        error: str,
        approval_id: str | None = None,
    ) -> RunResult:
        if session.runtime.status == "running":
            session.runtime.status = "stopped"
        self._event(session, type="agent", name="stop", status=reason, preview=reason)
        self._freeze(session)
        self.store.save(session)
        return self._result(session, reason, "", error=error, approval_id=approval_id)

    def _remember(self, session: Session, tool_call_id: str, name: str, argument: str, text: str) -> None:
        for item in session.runtime.observations:
            if item["tool_call_id"] == tool_call_id:
                item["name"] = name
                item["argument"] = argument
                item["text"] = text
                return
        session.runtime.observations.append(
            {
                "tool_call_id": tool_call_id,
                "name": name,
                "argument": argument,
                "text": text,
            }
        )

    def _illegal(self, message: AssistantMessage) -> str | None:
        call = message.tool_call
        if call is None or call.name == "" or call.tool_call_id == "":
            return "illegal_tool_call"
        if len(call.tool_call_id) > 64 or any(char not in _TOOL_CALL_ID_CHARS for char in call.tool_call_id):
            return "illegal_tool_call"
        return None

    def _ensure_trace(self, session: Session) -> None:
        if not session.trace_id:
            session.trace_id = f"trc_{uuid4().hex}"

    def _begin_segment(self) -> None:
        self._segment_start = self._sample()

    def _sample(self) -> float:
        self._last_now = self._clock()
        return self._last_now

    def _over_time(self, session: Session) -> bool:
        return self._active(session) >= self.timeout_s

    def _active(self, session: Session) -> float:
        now = self._sample()
        return session.runtime.active_seconds + max(0.0, now - self._segment_start)

    def _freeze(self, session: Session) -> None:
        # 再读一次时钟。模型补全返回或失败时，耗时才算进这一段，不能沿用调用前的采样。
        if self._last_now is None:
            return
        now = self._sample()
        session.runtime.active_seconds += max(0.0, now - self._segment_start)
        self._segment_start = now

    def _event(
        self,
        session: Session,
        *,
        type: str,
        name: str,
        status: str,
        preview: str,
        tool_call_id: str = "",
    ) -> None:
        item: dict[str, object] = {
            "trace_id": session.trace_id,
            "session_id": session.session_id,
            "type": type,
            "name": name,
            "status": status,
            "preview": _limit(preview, 200),
        }
        if tool_call_id:
            item["tool_call_id"] = tool_call_id
        session.trace.append(item)

    def _result(
        self,
        session: Session,
        reason: str,
        content: str,
        *,
        error: str | None = None,
        approval_id: str | None = None,
    ) -> RunResult:
        ids = [item["tool_call_id"] for item in session.runtime.observations]
        if session.runtime.paused_tool_call_id and session.runtime.paused_tool_call_id not in ids:
            ids.append(session.runtime.paused_tool_call_id)
        return RunResult(
            stop_reason=reason,
            content=content,
            error=error,
            approval_id=approval_id,
            tool_call_ids=ids,
            observations=_texts(session),
            trace_id=session.trace_id,
        )


def _waiting_checkpoint(session: Session) -> dict[str, object] | None:
    paused = session.runtime.paused_tool_call_id
    if paused:
        current = session.checkpoint_for(paused)
        if current is not None and current.get("phase") == "waiting_approval":
            return current
    for item in session.checkpoints:
        if item.get("phase") == "waiting_approval":
            return item
    return None


def _stop_for(outcome: dict[str, object]) -> str:
    reason = str(outcome.get("stop_reason") or "")
    result = outcome.get("result")
    error = result.get("error") if isinstance(result, dict) else None
    if reason in {"waiting_approval", "approval_required"} or error == "approval_required":
        return "approval_required"
    if reason == "rejected" or error == "approval_rejected":
        return "rejected"
    if reason == "denied" or error in _POLICY_DENIALS:
        return "denied"
    if reason == "resume_needs_review":
        return "resume_needs_review"
    if outcome.get("ok") is True:
        return "continue"
    return "failed"


def _detail(outcome: dict[str, object], reason: str) -> str:
    result = outcome.get("result")
    if isinstance(result, dict):
        error = result.get("error")
        if isinstance(error, str) and error:
            return error
    return reason


def _approval_id(outcome: dict[str, object]) -> str | None:
    result = outcome.get("result")
    if not isinstance(result, dict):
        return None
    value = result.get("approval_id")
    if isinstance(value, str) and value:
        return value
    return None


def _observation_text(outcome: dict[str, object], argument: str) -> str:
    result = outcome.get("result")
    if isinstance(result, dict):
        text = result.get("text")
        if result.get("ok") is True and isinstance(text, str):
            return text
        if result.get("ok") is True and result.get("executed") is True:
            return argument
        error = result.get("error")
        if isinstance(error, str) and error:
            return error
    reason = outcome.get("stop_reason")
    return reason if isinstance(reason, str) else "failed"


def _texts(session: Session) -> list[str]:
    return [item["text"] for item in session.runtime.observations if item["text"]]


def _limit(text: str, max_chars: int) -> str:
    if len(text) <= max_chars:
        return text
    return text[:max_chars] + _TRUNCATED
