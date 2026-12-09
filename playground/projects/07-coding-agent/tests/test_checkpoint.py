# 这个文件证明危险动作会先写成检查点：进程死掉或换进程续跑时，不会把同一次意图再执行。
# 这里的子进程是另一个本机 Python，用来模拟保存后突然退出。它不是沙箱，也不发请求。
# 默认不访问网络，因为模型是测试里的假对象，工具也被换成了本进程里的桩。
# 还没有结果的写入意图，恢复时不能把文件创建出来。
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from coding_agent import CodingAgent, Session, SessionStatus, SessionStore, StateError, Workspace


def _repo(tmp_path: Path) -> Workspace:
    root = tmp_path / "repo"
    workspace = Workspace(root)
    (root / "README.md").write_text("project readme", encoding="utf-8")
    return workspace


def _tool(name: str, arguments: dict[str, object], call_id: str) -> dict[str, object]:
    return {
        "role": "assistant",
        "content": None,
        "tool_calls": [
            {
                "id": call_id,
                "type": "function",
                "function": {"name": name, "arguments": json.dumps(arguments, ensure_ascii=False)},
            }
        ],
    }


class ShellThenDone:
    def __init__(self) -> None:
        self.calls = 0

    def complete(
        self,
        messages: list[dict[str, object]],
        tools: object = None,
        **kwargs: object,
    ) -> dict[str, object]:
        del messages, tools, kwargs
        self.calls += 1
        if self.calls == 1:
            return _tool("shell", {"command": "pytest"}, "call_pytest")
        return {"role": "assistant", "content": "done"}


class RefuseModel:
    def complete(self, messages: object, tools: object = None, **kwargs: object) -> dict[str, object]:
        del messages, tools, kwargs
        raise AssertionError("model should not run while an intent is open")


def _child(tmp_path: Path, code: str) -> subprocess.CompletedProcess[str]:
    env = os.environ.copy()
    env["PYTHONPATH"] = str(Path(__file__).resolve().parents[1])
    env["PYTHONIOENCODING"] = "utf-8"
    env["SESSION_DIR"] = str(tmp_path / "state")
    env["SESSION_ID_FILE"] = str(tmp_path / "session_id.txt")
    return subprocess.run(
        [sys.executable, "-c", code],
        check=False,
        capture_output=True,
        text=True,
        encoding="utf-8",
        env=env,
    )


# 防止 shell 已经开始跑，磁盘上却还没有这次意图。
# 工具被调用时必须能从会话里读到它；跑完后意图要关掉，并留下同一次结果。
def test_shell_intent_is_saved_before_the_process_runs(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    workspace = _repo(tmp_path)
    store = SessionStore(tmp_path / "state", workspace_root=workspace.root)
    session = Session.create("run pytest")
    seen: list[str] = []

    def spy(name: str, args: dict[str, object], **kwargs: object) -> dict[str, object]:
        del name, args, kwargs
        loaded = store.load(session.session_id)
        intent = loaded.open_intent()
        assert intent is not None
        assert intent["name"] == "shell"
        seen.append(str(intent["tool_call_id"]))
        return {"ok": True, "output": "1 passed", "preview": "1 passed"}

    monkeypatch.setattr("coding_agent.agent.execute_tool", spy)
    result = CodingAgent(workspace, ShellThenDone(), store=store).run("run pytest", session)
    assert seen == ["call_pytest"]
    assert result.stop_reason == "completed"
    saved = store.load(session.session_id)
    assert saved.open_intent() is None
    assert saved.completed_result("call_pytest") == {
        "ok": True,
        "output": "1 passed",
        "preview": "1 passed",
    }


# 防止进程在 shell 意图还开着时被杀掉，恢复后续跑把同一条命令再执行一次。
# 结果未知时只能停在需要人工复查，不能再进工具。
def test_killed_shell_intent_is_not_rerun(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    workspace = _repo(tmp_path)
    completed = _child(
        tmp_path,
        (
            "import os\n"
            "from pathlib import Path\n"
            "from coding_agent.session import Session, SessionStore\n"
            "session = Session.create('run pytest')\n"
            "session.begin_intent('call_pytest', 'shell', {'command': 'pytest'})\n"
            "SessionStore(Path(os.environ['SESSION_DIR'])).save(session)\n"
            "Path(os.environ['SESSION_ID_FILE']).write_text(session.session_id, encoding='ascii')\n"
            "os._exit(3)\n"
        ),
    )
    assert completed.returncode == 3, completed.stderr
    session_id = (tmp_path / "session_id.txt").read_text(encoding="ascii").strip()
    loaded = SessionStore(tmp_path / "state").load(session_id)

    def fail_if_called(*args: object, **kwargs: object) -> dict[str, object]:
        del args, kwargs
        raise AssertionError("shell ran after a killed intent")

    monkeypatch.setattr("coding_agent.agent.execute_tool", fail_if_called)
    result = CodingAgent(workspace, RefuseModel(), store=SessionStore(tmp_path / "state")).run(
        loaded.state.goal,
        loaded,
    )
    assert result.stop_reason == "resume_needs_review"
    assert loaded.status is SessionStatus.PAUSED
    assert not any(item.get("type") == "tool" for item in result.trace)


# 防止换一个进程后，已经完成的 shell 检查点被当成新任务再跑。
# 执行桩一次都不该被碰到，完成名单里的 shell 也只能有一条。
def test_completed_shell_is_not_rerun_in_a_new_process(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    workspace = _repo(tmp_path)
    state = tmp_path / "done-state"
    env_dir = tmp_path / "child-home"
    env_dir.mkdir()
    completed = subprocess.run(
        [
            sys.executable,
            "-c",
            (
                "import os\n"
                "from pathlib import Path\n"
                "from coding_agent.session import Session, SessionStore\n"
                "session = Session.create('run pytest')\n"
                "session.state.done.append('shell')\n"
                "session.complete_checkpoint('call_pytest', 'shell', {'command': 'pytest'}, "
                "{'ok': True, 'output': '1 passed', 'preview': '1 passed'})\n"
                "SessionStore(Path(os.environ['SESSION_DIR'])).save(session)\n"
                "Path(os.environ['SESSION_ID_FILE']).write_text(session.session_id, encoding='ascii')\n"
            ),
        ],
        check=False,
        capture_output=True,
        text=True,
        encoding="utf-8",
        env={
            **os.environ,
            "PYTHONPATH": str(Path(__file__).resolve().parents[1]),
            "PYTHONIOENCODING": "utf-8",
            "SESSION_DIR": str(state),
            "SESSION_ID_FILE": str(env_dir / "session_id.txt"),
        },
    )
    assert completed.returncode == 0, completed.stderr
    session_id = (env_dir / "session_id.txt").read_text(encoding="ascii").strip()
    loaded = SessionStore(state).load(session_id)
    calls: list[str] = []

    def fail_if_called(*args: object, **kwargs: object) -> dict[str, object]:
        del args, kwargs
        calls.append("ran")
        return {"ok": True}

    monkeypatch.setattr("coding_agent.agent.execute_tool", fail_if_called)
    result = CodingAgent(workspace, ShellThenDone(), store=SessionStore(state)).run(loaded.state.goal, loaded)
    assert calls == []
    assert result.stop_reason == "completed"
    assert loaded.state.done.count("shell") == 1


# 防止只记下「准备写文件」、还没有结果时，恢复就把文件创建出来。
# 已经完成的写入再遇到同一调用，也不能把磁盘上已有的内容改掉。
def test_write_without_a_result_does_not_create_the_file(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    workspace = _repo(tmp_path)
    store = SessionStore(tmp_path / "state", workspace_root=workspace.root)
    session = Session.create("写入说明")
    session.begin_intent("call_write", "write_file", {"path": "notes.txt", "content": "hello"})
    store.save(session)

    def fail_if_called(*args: object, **kwargs: object) -> dict[str, object]:
        del args, kwargs
        raise AssertionError("write ran")

    monkeypatch.setattr("coding_agent.agent.execute_tool", fail_if_called)
    loaded = store.load(session.session_id)
    result = CodingAgent(workspace, RefuseModel(), store=store).run("写入说明", loaded)
    assert result.stop_reason == "resume_needs_review"
    assert not (workspace.root / "notes.txt").exists()

    done = Session.create("写入说明")
    done.complete_checkpoint(
        "call_write",
        "write_file",
        {"path": "notes.txt", "content": "hello"},
        {"ok": True, "preview": "hello", "patch": "diff", "path": "notes.txt", "byte_count": 5, "created": True},
    )
    notes = workspace.root / "notes.txt"
    notes.write_text("keep", encoding="utf-8")
    store.save(done)

    class WriteThenDone:
        def __init__(self) -> None:
            self.calls = 0

        def complete(
            self,
            messages: list[dict[str, object]],
            tools: object = None,
            **kwargs: object,
        ) -> dict[str, object]:
            del messages, tools, kwargs
            self.calls += 1
            if self.calls == 1:
                return _tool("write_file", {"path": "notes.txt", "content": "hello"}, "call_write")
            return {"role": "assistant", "content": "done"}

    monkeypatch.setattr("coding_agent.agent.execute_tool", fail_if_called)
    replayed = CodingAgent(workspace, WriteThenDone(), store=store).run("写入说明", done)
    assert replayed.stop_reason == "completed"
    assert notes.read_text(encoding="utf-8") == "keep"


# 防止暂停之后还继续后面的步骤，或已取消的会话还能再启动。
# 开跑前暂停则没有工具事件；取消后再 run 要报 session_closed。中途暂停时可以记下当前工具，但停因必须是 paused。
def test_pause_and_cancel_stop_between_steps(tmp_path: Path) -> None:
    workspace = _repo(tmp_path)
    agent = CodingAgent(workspace)
    session = Session.create("读取 README")
    agent.pause()
    paused = agent.run("读取 README", session)
    assert paused.stop_reason == "paused"
    assert session.status is SessionStatus.PAUSED
    assert not any(item.get("type") == "tool" for item in paused.trace)
    continued = agent.run("读取 README", session)
    assert continued.stop_reason == "completed"
    assert any(item["name"] == "read_file" and item["ok"] for item in continued.trace)

    cancelling = CodingAgent(workspace)
    cancelled_session = Session.create("读取 README")
    cancelling.cancel()
    cancelled = cancelling.run("读取 README", cancelled_session)
    assert cancelled.stop_reason == "cancelled"
    assert cancelled_session.status is SessionStatus.CANCELLED
    with pytest.raises(StateError, match="session_closed"):
        cancelling.run("读取 README", cancelled_session)

    holder: dict[str, CodingAgent] = {}

    class PauseAfterModel:
        def complete(
            self,
            messages: list[dict[str, object]],
            tools: object = None,
            **kwargs: object,
        ) -> dict[str, object]:
            del messages, tools, kwargs
            holder["agent"].pause()
            return _tool("read_file", {"path": "README.md"}, "call_read_file")

    mid = CodingAgent(workspace, PauseAfterModel())
    holder["agent"] = mid
    mid_session = Session.create("读取 README")
    stopped = mid.run("读取 README", mid_session)
    assert stopped.stop_reason == "paused"
    assert [item["name"] for item in stopped.trace if item["type"] == "tool"] == ["read_file"]
