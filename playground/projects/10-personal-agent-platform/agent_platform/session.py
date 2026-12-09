# 学习路线：Project 10 · 第一刀只做会话。
# 一份会话只属于一个用户，文件放在工作区外面，避免以后的文件工具改到它。
# 历史列表保留全文。提示词只复制最近几轮，并写上省略了多少轮。
# 检查点记在这份会话里：已完成的可以重放，没做完的意图恢复时要停。

"""One-user session stored outside the workspace."""

from __future__ import annotations

import copy
import json
import os
import re
import uuid
from dataclasses import dataclass, field
from pathlib import Path

from agent_platform.errors import ConfigurationError, StateError

_USER_ID = re.compile(r"[A-Za-z0-9_-]{1,64}")
_SESSION_ID = re.compile(r"ses_[0-9a-f]{32}")
_ROLES = {"user", "assistant"}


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
    trace: list[dict[str, object]] = field(default_factory=list)
    trace_id: str = ""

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
        """Return a side effect that was recorded but not finished."""
        for item in self.checkpoints:
            if item.get("phase") == "intent":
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

    def begin_intent(self, tool_call_id: str, name: str, arguments: dict[str, object]) -> None:
        """Record the plan before the side effect. The same id is not queued twice."""
        if self._checkpoint_for(tool_call_id) is not None:
            return
        self.checkpoints.append(
            {
                "tool_call_id": tool_call_id,
                "name": name,
                "phase": "intent",
                "arguments": copy.deepcopy(arguments),
                "result": None,
            }
        )

    def complete_checkpoint(
        self,
        tool_call_id: str,
        name: str,
        arguments: dict[str, object],
        result: dict[str, object],
    ) -> None:
        """Mark the intent finished and keep the result for replay."""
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

    def to_dict(self) -> dict[str, object]:
        return {
            "user_id": self.user_id,
            "session_id": self.session_id,
            "turns": [{"role": turn.role, "text": turn.text} for turn in self.turns],
            "checkpoints": self.checkpoints,
            "trace": self.trace,
            "trace_id": self.trace_id,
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
            trace=_require_trace(payload.get("trace", [])),
            trace_id=_optional_trace_id(payload.get("trace_id", "")),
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


def _require_user_id(value: object) -> str:
    if not isinstance(value, str) or _USER_ID.fullmatch(value) is None:
        raise StateError("invalid_user_id")
    return value


def _require_checkpoints(value: object) -> list[dict[str, object]]:
    if not isinstance(value, list):
        raise StateError("invalid_session")
    rows: list[dict[str, object]] = []
    for item in value:
        if not isinstance(item, dict) or item.get("phase") not in {"intent", "completed"}:
            raise StateError("invalid_session")
        if not isinstance(item.get("tool_call_id"), str):
            raise StateError("invalid_session")
        rows.append(item)
    return rows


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
