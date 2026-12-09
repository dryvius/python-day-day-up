# 这个文件在学：一次编程任务的目标、对话、轨迹和检查点怎样存成会话，以及怎样从磁盘读回来。
# 检查点记住“打算做”和“已经做完”。恢复时可以重放已完成的结果，避免副作用再做一遍。
# 会话文件必须放在工作区外面，否则写文件工具可能改掉助手自己的记忆。
# 它不执行工具，也不批准命令。

from __future__ import annotations

import copy
import json
import os
import re
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from uuid import uuid4

from coding_agent.approval import ApprovalStatus
from coding_agent.errors import StateError

SCHEMA_VERSION = 1
_CHECKPOINT_PHASES = {
    "intent",
    "waiting_approval",
    "executing",
    "completed",
    "rejected",
    "denied",
    "failed",
}
# intent：还没开始，结果未知。executing：已经开始执行，结果还没落下。
# waiting_approval 不在这里，批准之后可以继续。
_UNCERTAIN_PHASES = {"intent", "executing"}
_APPROVAL_STATUS = {status.value for status in ApprovalStatus}
_SESSION_ID = re.compile(r"ses_[0-9a-f]{12,32}\Z")


# 接着做同一目标、改目标，或另起一个新任务。调用方必须显式选一种。
class GoalAction(Enum):
    CONTINUE = "continue"
    UPDATE_GOAL = "update_goal"
    NEW_TASK = "new_task"


# 会话走到哪一步。取消是终态，不能靠原会话悄悄继续。
class SessionStatus(Enum):
    CREATED = "created"
    RUNNING = "running"
    PAUSED = "paused"
    RESUMING = "resuming"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


# 给模型看的任务板：目标、已做、待做、批准情况和剩余步数。
@dataclass
class TaskState:
    goal: str
    done: list[str] = field(default_factory=list)
    pending: list[str] = field(default_factory=list)
    approval: str = "none"
    budget_steps: int = 0

    # 收成短文本，压缩上下文时用它代替整段旧对话。
    def render(self) -> str:
        done = ", ".join(self.done) or "-"
        pending = ", ".join(self.pending) or "-"
        return (
            f"goal: {self.goal}\n"
            f"done: {done}\n"
            f"pending: {pending}\n"
            f"approval: {self.approval}\n"
            f"budget_steps: {self.budget_steps}"
        )


# 一次可恢复的编程任务。消息、轨迹和检查点都挂在这一份状态上。
@dataclass
class Session:
    session_id: str
    run_id: str
    state: TaskState
    messages: list[dict[str, object]] = field(default_factory=list)
    trace: list[dict[str, object]] = field(default_factory=list)
    patches: list[str] = field(default_factory=list)
    compacted: bool = False
    stop_reason: str = ""
    status: SessionStatus = SessionStatus.CREATED
    checkpoints: list[dict[str, object]] = field(default_factory=list)
    approvals: list[dict[str, object]] = field(default_factory=list)
    trace_id: str = ""

    # 为新目标分配会话编号和运行编号。此时还没有执行任何工具。
    @classmethod
    def create(cls, goal: str) -> Session:
        return cls(
            session_id=f"ses_{uuid4().hex[:12]}",
            run_id=f"run_{uuid4().hex[:12]}",
            state=TaskState(goal=goal),
            trace_id=f"trc_{uuid4().hex}",
        )

    # 收成可写入磁盘的字典。消息和检查点是深拷贝，避免外面改到内存里的会话。
    def to_dict(self) -> dict[str, object]:
        return {
            "schema_version": SCHEMA_VERSION,
            "session_id": self.session_id,
            "run_id": self.run_id,
            "status": self.status.value,
            "state": {
                "goal": self.state.goal,
                "done": list(self.state.done),
                "pending": list(self.state.pending),
                "approval": self.state.approval,
                "budget_steps": self.state.budget_steps,
            },
            "messages": copy.deepcopy(self.messages),
            "trace": copy.deepcopy(self.trace),
            "patches": list(self.patches),
            "compacted": self.compacted,
            "stop_reason": self.stop_reason,
            "checkpoints": copy.deepcopy(self.checkpoints),
            "approvals": copy.deepcopy(self.approvals),
            "trace_id": self.trace_id,
        }

    # 从字典还原会话。版本不对、状态名不认识或检查点形状坏了，就拒绝装载。
    @classmethod
    def from_dict(cls, payload: object) -> Session:
        data = _require_mapping(payload, "invalid_session")
        version = data.get("schema_version")
        if version != SCHEMA_VERSION:
            raise StateError("unknown_schema_version")
        state = _require_mapping(data.get("state"), "invalid_session")
        status_text = _require_str(data.get("status"), "invalid_session")
        try:
            status = SessionStatus(status_text)
        except ValueError as exc:
            raise StateError("unknown_session_status") from exc
        return cls(
            session_id=_require_session_id(data.get("session_id")),
            run_id=_require_str(data.get("run_id"), "invalid_session"),
            status=status,
            state=TaskState(
                goal=_require_text(state.get("goal"), "invalid_session"),
                done=_require_str_list(state.get("done"), "invalid_session"),
                pending=_require_str_list(state.get("pending"), "invalid_session"),
                approval=_require_text(state.get("approval"), "invalid_session"),
                budget_steps=_require_int(state.get("budget_steps"), "invalid_session"),
            ),
            messages=_require_dict_list(data.get("messages"), "invalid_session"),
            trace=_require_dict_list(data.get("trace"), "invalid_session"),
            patches=_require_str_list(data.get("patches"), "invalid_session"),
            compacted=_require_bool(data.get("compacted"), "invalid_session"),
            stop_reason=_require_text(data.get("stop_reason"), "invalid_session"),
            checkpoints=_require_checkpoints(data.get("checkpoints", [])),
            approvals=_require_approvals(data.get("approvals", [])),
            trace_id=_optional_text(data.get("trace_id", ""), "invalid_session"),
        )

    # 找出还停在“打算做”的检查点。有它时，恢复不能自动把副作用再做一遍。
    def open_intent(self) -> dict[str, object] | None:
        """Return a side effect whose result is still unknown.

        ``waiting_approval`` is not unknown: the command has not run, and the
        same call can continue after the host decides.
        """
        for item in self.checkpoints:
            if item.get("phase") in _UNCERTAIN_PHASES:
                return item
        return None

    # 找出某个工具调用已经完成的结果，供恢复时重放，而不是重新执行。
    def completed_result(self, tool_call_id: str) -> dict[str, object] | None:
        for item in self.checkpoints:
            if item.get("tool_call_id") == tool_call_id and item.get("phase") == "completed":
                result = item.get("result")
                if isinstance(result, dict):
                    return result
        return None

    # 在真正写文件或跑命令之前，先记下意图。同一调用只记一次。
    def begin_intent(self, tool_call_id: str, name: str, arguments: dict[str, object]) -> None:
        if self._checkpoint_for(tool_call_id) is not None:
            return  # 同一工具调用的意图只记一次，避免恢复时重复排队
        self.checkpoints.append(
            {
                "tool_call_id": tool_call_id,
                "name": name,
                "phase": "intent",
                "arguments": copy.deepcopy(arguments),
                "approval_id": None,
                "result": None,
            }
        )

    def checkpoint_for(self, tool_call_id: str) -> dict[str, object] | None:
        return self._checkpoint_for(tool_call_id)

    def update_checkpoint(
        self,
        tool_call_id: str,
        *,
        phase: str,
        result: dict[str, object] | None,
        approval_id: str | None = None,
    ) -> None:
        """Move a call between non-success phases. Success still uses complete_checkpoint."""
        if phase not in _CHECKPOINT_PHASES or phase == "completed":
            raise StateError("invalid_checkpoint")
        current = self._checkpoint_for(tool_call_id)
        if current is None:
            raise StateError("missing_checkpoint")
        if phase in _UNCERTAIN_PHASES and result is not None:
            raise StateError("invalid_checkpoint")
        current["phase"] = phase
        current["result"] = copy.deepcopy(result) if isinstance(result, dict) else None
        if approval_id is not None:
            current["approval_id"] = approval_id

    # 把意图推进到已完成，并保存结果。已完成的副作用不能靠同一记录再执行一次。
    def complete_checkpoint(
        self,
        tool_call_id: str,
        name: str,
        arguments: dict[str, object],
        result: dict[str, object],
    ) -> None:
        if result.get("error") == "approval_required":
            raise StateError("approval_not_complete")
        stored = copy.deepcopy(result)
        current = self._checkpoint_for(tool_call_id)
        if current is None:
            self.checkpoints.append(
                {
                    "tool_call_id": tool_call_id,
                    "name": name,
                    "phase": "completed",
                    "arguments": copy.deepcopy(arguments),
                    "result": stored,
                }
            )
            return
        current["name"] = name
        current["phase"] = "completed"
        current["arguments"] = copy.deepcopy(arguments)
        current["result"] = stored

    def _checkpoint_for(self, tool_call_id: str) -> dict[str, object] | None:
        for item in self.checkpoints:
            if item.get("tool_call_id") == tool_call_id:
                return item
        return None

    # 先写临时文件再替换，避免写到一半断电后留下半截会话。
    def save(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_suffix(path.suffix + ".tmp")
        temporary.write_text(
            json.dumps(self.to_dict(), ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        os.replace(temporary, path)

    # 从磁盘读回会话。文件缺失、读失败或 JSON 损坏，都变成明确的状态错误。
    @classmethod
    def load(cls, path: Path) -> Session:
        try:
            text = path.read_text(encoding="utf-8")
        except FileNotFoundError as exc:
            raise StateError("session_not_found") from exc
        except OSError as exc:
            raise StateError("session_unreadable") from exc
        try:
            payload = json.loads(text)
        except json.JSONDecodeError as exc:
            raise StateError("corrupt_session") from exc
        return cls.from_dict(payload)


# 继续时目标必须一致；更新目标时保留旧对话，只追加一条新的用户消息。
def apply_goal(session: Session, goal: str, action: GoalAction) -> None:
    """Keep or replace the goal without dropping the existing transcript."""
    if action is GoalAction.CONTINUE:
        if session.state.goal != goal:
            raise StateError("goal_mismatch")
        return
    if action is GoalAction.UPDATE_GOAL:
        session.state.goal = goal
        if session.messages:
            session.messages.append({"role": "user", "content": goal})
        return
    raise StateError("unknown_goal_action")


# 把会话存在工作区之外。文件名用会话编号，后缀固定为 json。
class SessionStore:
    """Persist sessions outside the workspace. ``.json`` is a writable suffix."""

    def __init__(self, directory: Path, *, workspace_root: Path | None = None) -> None:
        self.directory = directory.resolve()
        if workspace_root is not None and _is_inside(self.directory, workspace_root.resolve()):
            raise StateError("state_inside_workspace")  # 会话不能写进工作区，否则写文件工具能改掉记忆
        self.directory.mkdir(parents=True, exist_ok=True)

    # 由会话编号得到存储路径。编号形状不对就拒绝，避免路径被拼出目录外。
    def path_for(self, session_id: str) -> Path:
        checked = _require_session_id(session_id)
        return self.directory / f"{checked}.json"

    # 把这份会话写到它自己的路径上。
    def save(self, session: Session) -> Path:
        path = self.path_for(session.session_id)
        session.save(path)
        return path

    # 读回会话，并确认文件里的编号和请求的编号是同一个。
    def load(self, session_id: str) -> Session:
        loaded = Session.load(self.path_for(session_id))
        if loaded.session_id != session_id:
            raise StateError("session_id_mismatch")
        return loaded


def _is_inside(path: Path, root: Path) -> bool:
    try:
        path.relative_to(root)
    except ValueError:
        return False
    return True


def _require_session_id(value: object) -> str:
    if not isinstance(value, str) or _SESSION_ID.fullmatch(value) is None:
        raise StateError("invalid_session_id")
    return value


def _require_mapping(value: object, code: str) -> dict[str, object]:
    if not isinstance(value, dict):
        raise StateError(code)
    return value


def _require_str(value: object, code: str) -> str:
    if not isinstance(value, str) or value == "":
        raise StateError(code)
    return value


def _optional_text(value: object, code: str) -> str:
    if not isinstance(value, str):
        raise StateError(code)
    return value


def _require_text(value: object, code: str) -> str:
    if not isinstance(value, str):
        raise StateError(code)
    return value


def _require_bool(value: object, code: str) -> bool:
    if not isinstance(value, bool):
        raise StateError(code)
    return value


def _require_int(value: object, code: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise StateError(code)
    return value


def _require_str_list(value: object, code: str) -> list[str]:
    if not isinstance(value, list) or any(not isinstance(item, str) for item in value):
        raise StateError(code)
    return list(value)


def _require_checkpoints(value: object) -> list[dict[str, object]]:
    if not isinstance(value, list):
        raise StateError("invalid_session")
    cleaned: list[dict[str, object]] = []
    for item in value:
        if not isinstance(item, dict):
            raise StateError("invalid_session")
        phase = item.get("phase")
        if phase not in _CHECKPOINT_PHASES:
            raise StateError("invalid_session")
        result = item.get("result")
        arguments = item.get("arguments")
        if not isinstance(arguments, dict):
            raise StateError("invalid_session")
        if phase in _UNCERTAIN_PHASES and result is not None:
            raise StateError("invalid_session")  # 还没做完的意图不能带着结果，否则会假装已经执行过
        if phase == "completed" and not isinstance(result, dict):
            raise StateError("invalid_session")
        if result is not None and not isinstance(result, dict):
            raise StateError("invalid_session")
        approval_id = item.get("approval_id")
        if approval_id is not None and not isinstance(approval_id, str):
            raise StateError("invalid_session")
        cleaned.append(
            {
                "tool_call_id": _require_str(item.get("tool_call_id"), "invalid_session"),
                "name": _require_str(item.get("name"), "invalid_session"),
                "phase": phase,
                "arguments": copy.deepcopy(arguments),
                "approval_id": approval_id,
                "result": copy.deepcopy(result) if isinstance(result, dict) else None,
            }
        )
    return cleaned


def _require_approvals(value: object) -> list[dict[str, object]]:
    if not isinstance(value, list):
        raise StateError("invalid_session")
    rows: list[dict[str, object]] = []
    for item in value:
        if not isinstance(item, dict):
            raise StateError("invalid_session")
        status = item.get("status")
        approval_id = item.get("approval_id")
        if status not in _APPROVAL_STATUS or not isinstance(approval_id, str) or approval_id == "":
            raise StateError("invalid_session")
        error = item.get("error")
        exit_code = item.get("exit_code")
        tool_call_id = item.get("tool_call_id", "")
        if error is not None and not isinstance(error, str):
            raise StateError("invalid_session")
        if exit_code is not None and (isinstance(exit_code, bool) or not isinstance(exit_code, int)):
            raise StateError("invalid_session")
        if not isinstance(tool_call_id, str):
            raise StateError("invalid_session")
        rows.append(
            {
                "approval_id": approval_id,
                "command": _require_str(item.get("command"), "invalid_session"),
                "cwd": _require_str(item.get("cwd"), "invalid_session"),
                "policy_digest": _require_str(item.get("policy_digest"), "invalid_session"),
                "status": status,
                "error": error,
                "exit_code": exit_code,
                "tool_call_id": tool_call_id,
            }
        )
    return rows


def _require_dict_list(value: object, code: str) -> list[dict[str, object]]:
    if not isinstance(value, list) or any(not isinstance(item, dict) for item in value):
        raise StateError(code)
    return copy.deepcopy(value)
