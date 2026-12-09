# 学习路线：Project 10 · 第一刀只做会话。
# 一份会话只属于一个用户，文件放在工作区外面，避免以后的文件工具改到它。
# 历史列表保留全文。提示词只复制最近几轮，并写上省略了多少轮。
# 检查点记在这份会话里。批准记录也写在同一份文件里。
# 已完成的可以重放。还停在 intent 或 executing 的，恢复时要停下来等人。

"""One-user session stored outside the workspace."""

from __future__ import annotations

import copy
import json
import os
import re
import uuid
from dataclasses import dataclass, field
from pathlib import Path

from agent_platform.approval import APPROVAL_STATUS_VALUES
from agent_platform.errors import ConfigurationError, StateError

CHECKPOINT_PHASES = {
    "intent",
    "waiting_approval",
    "executing",
    "completed",
    "rejected",
    "failed",
    "denied",
    "resume_needs_review",
}
# 这三相对结果还没有把握。waiting_approval 不在里面，批准流程可以继续。
UNCERTAIN_CHECKPOINT_PHASES = {"intent", "executing", "resume_needs_review"}
_FINAL_CHECKPOINT_PHASES = {"completed", "rejected", "failed", "denied"}
_RESULT_REQUIRED = {"completed"}
_RESULT_FORBIDDEN = {"intent", "executing"}

_USER_ID = re.compile(r"[A-Za-z0-9_-]{1,64}")
_SESSION_ID = re.compile(r"ses_[0-9a-f]{32}")
_ROLES = {"user", "assistant"}
RUNTIME_STATUSES = {"idle", "running", "waiting_approval", "completed", "stopped"}


@dataclass
class RuntimeState:
    """Resume cursor for one agent run. Old session files omit this and stay idle."""

    goal: str = ""
    steps_used: int = 0
    tool_calls_used: int = 0
    active_seconds: float = 0.0
    observations: list[dict[str, str]] = field(default_factory=list)
    paused_tool_call_id: str = ""
    status: str = "idle"

    def to_dict(self) -> dict[str, object]:
        return {
            "goal": self.goal,
            "steps_used": self.steps_used,
            "tool_calls_used": self.tool_calls_used,
            "active_seconds": self.active_seconds,
            "observations": copy.deepcopy(self.observations),
            "paused_tool_call_id": self.paused_tool_call_id,
            "status": self.status,
        }


@dataclass(frozen=True)
class Turn:
    role: str
    text: str


@dataclass
class Session:
    user_id: str
    session_id: str
    turns: list[Turn] = field(default_factory=list)
    checkpoints: list[dict[str, object]] = field(default_factory=list)
    approvals: list[dict[str, object]] = field(default_factory=list)
    trace: list[dict[str, object]] = field(default_factory=list)
    trace_id: str = ""
    runtime: RuntimeState = field(default_factory=RuntimeState)

    @classmethod
    def create(cls, user_id: str) -> Session:
        """Start an empty session for one user."""
        return cls(user_id=_require_user_id(user_id), session_id=f"ses_{uuid.uuid4().hex}")

    def add_turn(self, role: str, text: str) -> None:
        """Append one turn. The user id does not change."""
        if role not in _ROLES:
            raise StateError("invalid_role")
        if not isinstance(text, str) or text == "":
            raise StateError("empty_turn")
        self.turns.append(Turn(role, text))

    def prompt(self, *, history_window: int = 4) -> dict[str, object]:
        """Copy only the latest turns. Older turns stay on this object."""
        window = max(0, history_window)
        recent = self.turns[-window:] if window else []
        omitted = len(self.turns) - len(recent)
        lines = [
            f"用户：{self.user_id}",
            f"最近对话（省略更早的 {omitted} 轮）",
        ]
        if recent:
            lines.extend(f"{turn.role}：{turn.text}" for turn in recent)
        else:
            lines.append("（没有放入提示词的历史）")
        return {
            "prompt": "\n".join(lines),
            "omitted_turns": omitted,
            "recent_turns": len(recent),
        }

    def open_intent(self) -> dict[str, object] | None:
        """Return a side effect whose result is still unknown.

        ``intent`` was saved before the call. ``executing`` was saved after
        approval and before the result. ``resume_needs_review`` is waiting for
        a person. A call that is only waiting for approval is not returned.
        """
        for item in self.checkpoints:
            if item.get("phase") in UNCERTAIN_CHECKPOINT_PHASES:
                return item
        return None

    def completed_result(self, tool_call_id: str) -> dict[str, object] | None:
        """Return a stored result so the same call is not executed again."""
        for item in self.checkpoints:
            if item.get("tool_call_id") == tool_call_id and item.get("phase") == "completed":
                result = item.get("result")
                if isinstance(result, dict):
                    return result
        return None

    def begin_intent(
        self,
        tool_call_id: str,
        name: str,
        arguments: dict[str, object],
        *,
        argument_hash: str = "",
        approval_id: str | None = None,
        policy_digest: str = "",
    ) -> None:
        """Record the plan before the side effect. The same id is not queued twice."""
        if self._checkpoint_for(tool_call_id) is not None:
            return
        self.checkpoints.append(
            {
                "tool_call_id": tool_call_id,
                "name": name,
                "phase": "intent",
                "arguments": copy.deepcopy(arguments),
                "argument_hash": argument_hash,
                "approval_id": approval_id,
                "policy_digest": policy_digest,
                "reviewed": False,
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
        policy_digest: str | None = None,
        reviewed: bool | None = None,
    ) -> None:
        """Move one call to a new phase. Completed still means the tool succeeded."""
        if phase not in CHECKPOINT_PHASES:
            raise StateError("invalid_checkpoint")
        current = self._checkpoint_for(tool_call_id)
        if current is None:
            raise StateError("missing_checkpoint")
        if (
            current["phase"] in _FINAL_CHECKPOINT_PHASES
            and phase not in {current["phase"], "resume_needs_review"}
        ):
            raise StateError("checkpoint_closed")
        if phase == "completed" and reviewed is not True:
            _require_completed_result(result)
        if phase in _RESULT_FORBIDDEN and result is not None:
            raise StateError("invalid_checkpoint")
        current["phase"] = phase
        current["result"] = copy.deepcopy(result) if isinstance(result, dict) else None
        if approval_id is not None:
            current["approval_id"] = approval_id
        if policy_digest:
            current["policy_digest"] = policy_digest
        if reviewed is not None:
            current["reviewed"] = reviewed
        elif phase == "resume_needs_review":
            current["reviewed"] = False

    def complete_checkpoint(
        self,
        tool_call_id: str,
        name: str,
        arguments: dict[str, object],
        result: dict[str, object],
    ) -> None:
        """Mark a real success. An approval request is not a success."""
        _require_completed_result(result)
        stored = copy.deepcopy(result)
        current = self._checkpoint_for(tool_call_id)
        if current is not None and current["phase"] in _FINAL_CHECKPOINT_PHASES:
            raise StateError("checkpoint_closed")
        if current is None:
            self.checkpoints.append(
                {
                    "tool_call_id": tool_call_id,
                    "name": name,
                    "phase": "completed",
                    "arguments": copy.deepcopy(arguments),
                    "argument_hash": "",
                    "approval_id": None,
                    "policy_digest": "",
                    "reviewed": False,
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

    def to_dict(self) -> dict[str, object]:
        return {
            "user_id": self.user_id,
            "session_id": self.session_id,
            "turns": [{"role": turn.role, "text": turn.text} for turn in self.turns],
            "checkpoints": self.checkpoints,
            "approvals": self.approvals,
            "trace": self.trace,
            "trace_id": self.trace_id,
            "runtime": self.runtime.to_dict(),
        }

    @classmethod
    def from_dict(cls, payload: object) -> Session:
        if not isinstance(payload, dict):
            raise StateError("invalid_session")
        turns_raw = payload.get("turns")
        if not isinstance(turns_raw, list):
            raise StateError("invalid_session")
        turns: list[Turn] = []
        for item in turns_raw:
            if not isinstance(item, dict) or item.get("role") not in _ROLES:
                raise StateError("invalid_session")
            text = item.get("text")
            if not isinstance(text, str) or text == "":
                raise StateError("invalid_session")
            turns.append(Turn(str(item["role"]), text))
        return cls(
            user_id=_require_user_id(payload.get("user_id")),
            session_id=_require_session_id(payload.get("session_id")),
            turns=turns,
            checkpoints=_require_checkpoints(payload.get("checkpoints", [])),
            approvals=_require_approvals(payload.get("approvals", [])),
            trace=_require_trace(payload.get("trace", [])),
            trace_id=_optional_trace_id(payload.get("trace_id", "")),
            runtime=_require_runtime(payload.get("runtime", {})),
        )


class SessionStore:
    """Persist one JSON file per session, never inside the workspace."""

    def __init__(self, directory: Path, *, workspace_root: Path) -> None:
        root = workspace_root.resolve()
        if not root.is_dir():
            raise ConfigurationError("invalid_workspace")
        self.directory = directory.resolve()
        # 会话目录和工作区是同一个路径，或者落在工作区里面，都拒绝。
        if _is_inside(self.directory, root):
            raise StateError("state_inside_workspace")
        self.directory.mkdir(parents=True, exist_ok=True)

    def path_for(self, session_id: str) -> Path:
        checked = _require_session_id(session_id)
        return self.directory / f"{checked}.json"

    def save(self, session: Session) -> Path:
        """Write the session next to the real file, then replace it."""
        path = self.path_for(session.session_id)
        # 先写临时文件再替换，避免检查点写到一半时磁盘上只剩半段 JSON。
        temporary = path.with_suffix(".json.tmp")
        temporary.write_text(
            json.dumps(session.to_dict(), ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        os.replace(temporary, path)
        return path

    def load(self, session_id: str, *, user_id: str) -> Session:
        """Load one session. A different user id does not receive the file."""
        path = self.path_for(session_id)
        if not path.is_file():
            raise StateError("session_not_found")
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            raise StateError("invalid_session") from exc
        session = Session.from_dict(payload)
        if session.session_id != session_id:
            raise StateError("session_id_mismatch")
        if session.user_id != _require_user_id(user_id):
            raise StateError("user_mismatch")
        return session


def _is_inside(path: Path, root: Path) -> bool:
    try:
        path.relative_to(root)
    except ValueError:
        return False
    return True


def _require_completed_result(result: dict[str, object] | None) -> None:
    if not isinstance(result, dict):
        raise StateError("checkpoint_not_complete")
    if result.get("ok") is not True or result.get("executed") is not True:
        raise StateError("checkpoint_not_complete")
    if result.get("error") in {"approval_required", "approval_rejected"}:
        raise StateError("checkpoint_not_complete")


def _require_user_id(value: object) -> str:
    if not isinstance(value, str) or _USER_ID.fullmatch(value) is None:
        raise StateError("invalid_user_id")
    return value


def _require_checkpoints(value: object) -> list[dict[str, object]]:
    if not isinstance(value, list):
        raise StateError("invalid_session")
    rows: list[dict[str, object]] = []
    for item in value:
        if not isinstance(item, dict) or item.get("phase") not in CHECKPOINT_PHASES:
            raise StateError("invalid_session")
        tool_call_id = item.get("tool_call_id")
        name = item.get("name")
        if not isinstance(tool_call_id, str) or not isinstance(name, str):
            raise StateError("invalid_session")
        phase = str(item["phase"])
        arguments = item.get("arguments", {})
        if not isinstance(arguments, dict):
            raise StateError("invalid_session")
        result = item.get("result")
        if phase in _RESULT_FORBIDDEN and result is not None:
            raise StateError("invalid_session")
        if phase in _RESULT_REQUIRED and not isinstance(result, dict):
            raise StateError("invalid_session")
        if result is not None and not isinstance(result, dict):
            raise StateError("invalid_session")
        approval_id = item.get("approval_id")
        if approval_id is not None and not isinstance(approval_id, str):
            raise StateError("invalid_session")
        reviewed = item.get("reviewed", False)
        if not isinstance(reviewed, bool):
            raise StateError("invalid_session")
        rows.append(
            {
                "tool_call_id": tool_call_id,
                "name": name,
                "phase": phase,
                "arguments": copy.deepcopy(arguments),
                "argument_hash": _optional_text(item.get("argument_hash", "")),
                "approval_id": approval_id,
                "policy_digest": _optional_text(item.get("policy_digest", "")),
                "reviewed": reviewed,
                "result": copy.deepcopy(result) if isinstance(result, dict) else None,
            }
        )
    return rows


def _require_runtime(value: object) -> RuntimeState:
    if value in (None, {}):
        return RuntimeState()
    if not isinstance(value, dict):
        raise StateError("invalid_session")
    goal = value.get("goal", "")
    paused = value.get("paused_tool_call_id", "")
    status = value.get("status", "idle")
    steps = value.get("steps_used", 0)
    tools = value.get("tool_calls_used", 0)
    active = value.get("active_seconds", 0)
    if not isinstance(goal, str) or not isinstance(paused, str) or status not in RUNTIME_STATUSES:
        raise StateError("invalid_session")
    if isinstance(steps, bool) or not isinstance(steps, int) or steps < 0:
        raise StateError("invalid_session")
    if isinstance(tools, bool) or not isinstance(tools, int) or tools < 0:
        raise StateError("invalid_session")
    if isinstance(active, bool) or not isinstance(active, (int, float)) or active < 0:
        raise StateError("invalid_session")
    raw_observations = value.get("observations", [])
    if not isinstance(raw_observations, list):
        raise StateError("invalid_session")
    observations: list[dict[str, str]] = []
    for item in raw_observations:
        if not isinstance(item, dict):
            raise StateError("invalid_session")
        tool_call_id = item.get("tool_call_id")
        name = item.get("name")
        argument = item.get("argument")
        text = item.get("text")
        if not all(isinstance(part, str) for part in (tool_call_id, name, argument, text)):
            raise StateError("invalid_session")
        if tool_call_id == "":
            raise StateError("invalid_session")
        observations.append(
            {
                "tool_call_id": tool_call_id,
                "name": name,
                "argument": argument,
                "text": text,
            }
        )
    return RuntimeState(
        goal=goal,
        steps_used=steps,
        tool_calls_used=tools,
        active_seconds=float(active),
        observations=observations,
        paused_tool_call_id=paused,
        status=status,
    )


def _require_approvals(value: object) -> list[dict[str, object]]:
    if not isinstance(value, list):
        raise StateError("invalid_session")
    rows: list[dict[str, object]] = []
    for item in value:
        if not isinstance(item, dict):
            raise StateError("invalid_session")
        status = item.get("status")
        approval_id = item.get("approval_id")
        if status not in APPROVAL_STATUS_VALUES or not isinstance(approval_id, str) or approval_id == "":
            raise StateError("invalid_session")
        error = item.get("error")
        if error is not None and not isinstance(error, str):
            raise StateError("invalid_session")
        row = {
            "approval_id": approval_id,
            "command": _required_text(item.get("command")),
            "cwd": _required_text(item.get("cwd")),
            "policy_digest": _required_text(item.get("policy_digest")),
            "status": status,
            "error": error,
            "tool_call_id": _optional_text(item.get("tool_call_id", "")),
            "tool_name": _optional_text(item.get("tool_name", "")),
            "argument_hash": _optional_text(item.get("argument_hash", "")),
        }
        rows.append(row)
    return rows


def _optional_text(value: object) -> str:
    if not isinstance(value, str):
        raise StateError("invalid_session")
    return value


def _required_text(value: object) -> str:
    if not isinstance(value, str) or value == "":
        raise StateError("invalid_session")
    return value


def _require_trace(value: object) -> list[dict[str, object]]:
    if not isinstance(value, list) or any(not isinstance(item, dict) for item in value):
        raise StateError("invalid_session")
    return value


def _optional_trace_id(value: object) -> str:
    if value == "":
        return ""
    if not isinstance(value, str) or not value.startswith("trc_"):
        raise StateError("invalid_session")
    return value


def _require_session_id(value: object) -> str:
    if not isinstance(value, str) or _SESSION_ID.fullmatch(value) is None:
        raise StateError("invalid_session_id")
    return value
