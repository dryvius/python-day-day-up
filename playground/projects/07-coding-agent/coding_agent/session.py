from __future__ import annotations

from dataclasses import dataclass, field
from uuid import uuid4


@dataclass
class TaskState:
    goal: str
    done: list[str] = field(default_factory=list)
    pending: list[str] = field(default_factory=list)
    approval: str = "none"
    budget_steps: int = 0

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

    @classmethod
    def create(cls, goal: str) -> Session:
        return cls(
            session_id=f"ses_{uuid4().hex[:12]}",
            run_id=f"run_{uuid4().hex[:12]}",
            state=TaskState(goal=goal),
        )
