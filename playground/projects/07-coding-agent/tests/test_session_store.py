# 这个文件证明会话写在工作区外面，换一个进程也能按 id 读回，坏文件会变成明确的状态错误。
# 它还锁住继续、改目标、新任务对历史消息和旧会话的影响。
# 默认不访问网络：只读写临时目录。用来重载会话的子进程是普通本机 Python，不是沙箱。
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from coding_agent import (
    CodingAgent,
    GoalAction,
    Session,
    SessionStatus,
    SessionStore,
    StateError,
    Workspace,
)


def _repo(tmp_path: Path) -> Workspace:
    root = tmp_path / "repo"
    workspace = Workspace(root)
    (root / "README.md").write_text("project readme", encoding="utf-8")
    return workspace


# 防止会话文件写进仓库，或换进程后消息丢失、损坏 JSON 被当成一份空会话。
# 不同 session_id 不能串数据；缺文件、坏 JSON 和未知 schema 都要失败。
def test_saved_session_reloads_outside_the_workspace(tmp_path: Path) -> None:
    workspace = _repo(tmp_path)
    store = SessionStore(tmp_path / "state", workspace_root=workspace.root)
    session = Session.create("读取 README")
    session.messages = [
        {"role": "system", "content": "sys"},
        {"role": "user", "content": "读取 README"},
    ]
    session.state.done.append("read_file")
    session.trace.append({"step": 1, "name": "read_file", "ok": True})
    session.patches.append("diff")
    session.stop_reason = "completed"
    session.status = SessionStatus.COMPLETED
    path = store.save(session)

    loaded = SessionStore(tmp_path / "state").load(session.session_id)
    assert loaded.session_id == session.session_id
    assert loaded.messages[1]["content"] == "读取 README"
    assert loaded.state.done == ["read_file"]
    assert loaded.trace[0]["name"] == "read_file"
    assert loaded.patches == ["diff"]
    assert loaded.status is SessionStatus.COMPLETED
    assert path.parent == (tmp_path / "state").resolve()
    assert workspace.root not in path.parents

    env = os.environ.copy()
    env["PYTHONPATH"] = str(Path(__file__).resolve().parents[1])
    env["PYTHONIOENCODING"] = "utf-8"
    env["SESSION_DIR"] = str(tmp_path / "state")
    env["SESSION_ID"] = session.session_id
    completed = subprocess.run(
        [
            sys.executable,
            "-c",
            (
                "import os\n"
                "from pathlib import Path\n"
                "from coding_agent.session import SessionStore\n"
                "loaded = SessionStore(Path(os.environ['SESSION_DIR'])).load(os.environ['SESSION_ID'])\n"
                "print(loaded.messages[1]['content'])\n"
            ),
        ],
        check=False,
        capture_output=True,
        text=True,
        encoding="utf-8",
        env=env,
    )
    assert completed.returncode == 0, completed.stderr
    assert completed.stdout.strip() == "读取 README"

    other = Session.create("另一个任务")
    store.save(other)
    assert store.load(session.session_id).state.goal == "读取 README"
    assert store.load(other.session_id).state.goal == "另一个任务"

    path.write_text("{", encoding="utf-8")
    with pytest.raises(StateError, match="corrupt_session"):
        store.load(session.session_id)
    path.write_text('{"schema_version": 1}', encoding="utf-8")
    with pytest.raises(StateError, match="invalid_session"):
        store.load(session.session_id)
    payload = session.to_dict()
    payload["schema_version"] = 99
    path.write_text(json.dumps(payload), encoding="utf-8")
    with pytest.raises(StateError, match="unknown_schema_version"):
        store.load(session.session_id)
    with pytest.raises(StateError, match="session_not_found"):
        store.load("ses_" + "ab" * 6)


# 防止状态目录被指到仓库里面，让代理以后能读到或改掉自己的会话。
def test_state_directory_cannot_live_in_the_workspace(tmp_path: Path) -> None:
    workspace = _repo(tmp_path)
    with pytest.raises(StateError, match="state_inside_workspace"):
        SessionStore(workspace.root / "state", workspace_root=workspace.root)


# 防止「继续」悄悄改目标或重复记一次完成，或「新任务」把旧会话的目标冲掉。
# 目标不一致时必须拒绝，原来的用户消息要留在原会话里。
def test_goal_actions_keep_history(tmp_path: Path) -> None:
    workspace = _repo(tmp_path)
    store = SessionStore(tmp_path / "state", workspace_root=workspace.root)
    agent = CodingAgent(workspace)
    session = Session.create("读取 README")
    first = agent.run("读取 README", session)
    assert first.stop_reason == "completed"
    assert [item["content"] for item in session.messages if item["role"] == "user"] == ["读取 README"]
    assert "read_file" in session.state.done

    continued = agent.run("读取 README", session, action=GoalAction.CONTINUE)
    assert continued.session_id == first.session_id
    assert [item["content"] for item in session.messages if item["role"] == "user"] == ["读取 README"]
    assert session.state.done.count("read_file") == 1

    with pytest.raises(StateError, match="goal_mismatch"):
        agent.run("写入说明", session, action=GoalAction.CONTINUE)
    assert session.state.goal == "读取 README"

    updated = agent.run("写入说明", session)
    assert updated.session_id == first.session_id
    assert session.state.goal == "写入说明"
    assert [item["content"] for item in session.messages if item["role"] == "user"] == [
        "读取 README",
        "写入说明",
    ]
    assert "read_file" in session.state.done
    store.save(session)

    fresh = agent.run("读取 README", session, action=GoalAction.NEW_TASK)
    assert fresh.session_id != session.session_id
    assert session.state.goal == "写入说明"
    assert store.load(session.session_id).state.goal == "写入说明"
