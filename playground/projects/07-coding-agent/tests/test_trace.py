# 这个文件证明一轮运行会留下可对上的事件：同一次运行共用一个 trace_id。
# 默认模型是 FakeLLM，所以轨迹里的用量是估算，estimated 必须为 True。
# 写文件、拒绝 shell、pytest、检查点和恢复失败都要在轨迹里看得见，预览必须截断。
# 默认不访问网络。pytest 仍是普通本机子进程，不是沙箱。
from __future__ import annotations

from pathlib import Path

import pytest

from coding_agent import CodingAgent, Session, Workspace
from coding_agent.trace import PREVIEW_CHARS, preview

_OLD_KEYS = ("run_id", "session_id", "step", "type", "name", "ok", "error_class")


def _repo(tmp_path: Path) -> Workspace:
    root = tmp_path / "repo"
    workspace = Workspace(root)
    (root / "README.md").write_text("project readme", encoding="utf-8")
    tests = root / "tests"
    tests.mkdir()
    (tests / "test_smoke.py").write_text("def test_smoke() -> None:\n    assert True\n", encoding="utf-8")
    return workspace


def _bounded(event: dict[str, object]) -> None:
    assert len(str(event["input_preview"])) <= PREVIEW_CHARS + len("\n...[truncated]")
    assert len(str(event["output_preview"])) <= PREVIEW_CHARS + len("\n...[truncated]")


# 防止长文本原样进轨迹。预览必须截到固定长度，并带上 truncated 标记。
def test_preview_truncates() -> None:
    text = preview("x" * (PREVIEW_CHARS + 50))
    assert text.endswith("\n...[truncated]")
    assert len(text) == PREVIEW_CHARS + len("\n...[truncated]")


# 防止模型事件和工具事件拆成不同的 trace，或假模型用量被标成厂商实数。
# 每条事件的 event_id 要唯一，工具输出预览不能带回整段文件内容。
def test_one_trace_id_links_llm_tool_and_usage(tmp_path: Path) -> None:
    workspace = _repo(tmp_path)
    (workspace.root / "README.md").write_text("y" * 400, encoding="utf-8")
    result = CodingAgent(workspace).run("读取 README")
    assert result.trace_id.startswith("trc_")
    assert result.usage is not None
    assert result.usage["estimated"] is True
    assert {item["trace_id"] for item in result.trace} == {result.trace_id}
    assert len({item["event_id"] for item in result.trace}) == len(result.trace)
    tool = next(item for item in result.trace if item["type"] == "tool")
    for key in _OLD_KEYS:
        assert key in tool
    assert tool["name"] == "read_file"
    assert tool["ok"] is True
    llm = next(item for item in result.trace if item["type"] == "llm")
    assert llm["usage"]["estimated"] is True
    assert "[truncated]" in tool["output_preview"]
    for item in result.trace:
        _bounded(item)
    assert "y" * 250 not in tool["output_preview"]


# 防止写文件、拒绝 shell、跑测试或检查点没有对应事件，事后无法核对做了什么。
# shell 被拒绝时执行记录必须仍是空的；通过的 pytest 要留下退出码 0。
def test_write_shell_pytest_and_checkpoint_are_visible(tmp_path: Path) -> None:
    workspace = _repo(tmp_path)
    agent = CodingAgent(workspace)
    written = agent.run("写入说明")
    file_event = next(item for item in written.trace if item["type"] == "file")
    assert file_event["path"] == "notes.txt"
    assert file_event["byte_count"] == len("hello".encode("utf-8"))
    assert file_event["created"] is True
    assert any(item["type"] == "checkpoint" and item["name"] == "intent" for item in written.trace)
    assert any(item["type"] == "checkpoint" and item["name"] == "completed" for item in written.trace)

    shell_agent = CodingAgent(workspace)
    denied = shell_agent.run("请用 shell 删除仓库")
    assert denied.stop_reason == "approval_required"
    assert any(item["type"] == "shell" for item in denied.trace)
    approval = next(item for item in denied.trace if item["type"] == "approval")
    assert approval["error_class"] == "approval_required"
    assert shell_agent.executed_shell == []

    tested = CodingAgent(workspace, approved_commands={"pytest"}).run("运行测试")
    pytest_event = next(item for item in tested.trace if item["type"] == "pytest")
    assert pytest_event["ok"] is True
    assert pytest_event["exit_code"] == 0


# 防止未完成的写入意图在恢复时被悄悄执行，或工具抛错后轨迹里没有异常事件。
# 需要复查时不能出现 tool 事件；异常要记下工具名和错误类型。
def test_resume_and_exceptions_are_events(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    workspace = _repo(tmp_path)
    session = Session.create("写入说明")
    session.begin_intent("call_write", "write_file", {"path": "notes.txt", "content": "hello"})
    result = CodingAgent(workspace).run("写入说明", session)
    assert result.stop_reason == "resume_needs_review"
    assert result.trace_id == session.trace_id
    resume = next(item for item in result.trace if item["type"] == "resume")
    assert resume["name"] == "resume_needs_review"
    assert not any(item["type"] == "tool" for item in result.trace)

    failing = Session.create("读取 README")

    def explode(*args: object, **kwargs: object) -> dict[str, object]:
        del args, kwargs
        raise RuntimeError("boom")

    monkeypatch.setattr("coding_agent.agent.execute_tool", explode)
    with pytest.raises(RuntimeError, match="boom"):
        CodingAgent(workspace).run("读取 README", failing)
    failure = next(item for item in failing.trace if item["type"] == "exception")
    assert failure["name"] == "read_file"
    assert failure["error_class"] == "RuntimeError"
    assert "boom" in str(failure["error"])
