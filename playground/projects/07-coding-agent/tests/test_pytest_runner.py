# 这个文件证明跑测试会启动真实的本机 pytest 子进程，并用退出码区分通过、失败和超时。
# pytest 子进程不是沙箱：它用当前解释器和当前用户权限跑，测试代码仍可能碰仓库外的东西。
# shell=False 只表示参数是列表、不经 shell 解析，不是隔离。
# 默认不访问网络，是因为这些用例不发模型请求；默认 pytest 也会排除带 live 标记的联网用例。
from __future__ import annotations

import logging
import sys
from pathlib import Path

from coding_agent import Workspace, execute_tool, run_pytest


def _repo(tmp_path: Path) -> Workspace:
    root = tmp_path / "repo"
    workspace = Workspace(root)
    (root / "tests").mkdir()
    return workspace


def _write_test(workspace: Workspace, source: str) -> None:
    (workspace.root / "tests" / "test_sample.py").write_text(source, encoding="utf-8")


# 防止没真跑 pytest 也报成功。退出码、stdout 里的 1 passed 和日志都要来自这次子进程。
def test_passing_pytest_is_a_real_process(tmp_path: Path, caplog: object) -> None:
    workspace = _repo(tmp_path)
    _write_test(workspace, "def test_ok() -> None:\n    assert True\n")
    with caplog.at_level(logging.INFO, logger="coding_agent.testing"):  # type: ignore[attr-defined]
        result = run_pytest(workspace, timeout_s=30)
    assert result.passed is True
    assert result.exit_code == 0
    assert result.timed_out is False
    assert result.error is None
    assert "1 passed" in result.stdout
    assert any("pytest finish" in record.message for record in caplog.records)  # type: ignore[attr-defined]


# 防止断言失败仍被报成通过。退出码和错误类别必须是 tests_failed，输出里要留失败原因。
def test_failing_pytest_is_not_reported_as_success(tmp_path: Path) -> None:
    workspace = _repo(tmp_path)
    _write_test(workspace, "def test_bad() -> None:\n    assert False\n")
    result = run_pytest(workspace, timeout_s=30)
    assert result.passed is False
    assert result.exit_code == 1
    assert result.error == "tests_failed"
    assert result.timed_out is False
    combined = result.stdout + result.stderr
    assert "FAILED" in combined
    assert "assert False" in combined


# 防止挂起的测试被当成通过或普通失败。超时没有退出码，passed 必须为假。
def test_pytest_timeout_is_not_a_pass(tmp_path: Path) -> None:
    workspace = _repo(tmp_path)
    _write_test(
        workspace,
        "import time\n\ndef test_hang() -> None:\n    time.sleep(30)\n",
    )
    result = run_pytest(workspace, timeout_s=1)
    assert result.passed is False
    assert result.timed_out is True
    assert result.exit_code is None
    assert result.error == "tests_timed_out"


# 防止超长报错把整段输出塞进结果。stdout 和 stderr 都要截断，并标出 truncated。
def test_pytest_output_is_truncated(tmp_path: Path) -> None:
    workspace = _repo(tmp_path)
    _write_test(workspace, "def test_noise() -> None:\n    raise RuntimeError('x' * 20000)\n")
    result = run_pytest(workspace, timeout_s=30, max_output_chars=500)
    assert result.passed is False
    combined = result.stdout + result.stderr
    assert len(result.stdout) <= 500
    assert len(result.stderr) <= 500
    assert "[truncated]" in combined


# 防止「找不到解释器」和「解释器在但没有 pytest」被收成同一种错误。
def test_missing_interpreter_and_pytest_are_separate_errors(tmp_path: Path) -> None:
    workspace = _repo(tmp_path)
    missing = run_pytest(workspace, executable=str(workspace.root / "missing-python.exe"))
    assert missing.passed is False
    assert missing.error == "interpreter_missing"
    assert missing.timed_out is False

    unavailable = run_pytest(workspace, module="daydayup_pytest_missing", executable=sys.executable)
    assert unavailable.passed is False
    assert unavailable.error == "pytest_unavailable"
    assert unavailable.timed_out is False


# 防止 run_tests 接受仓库外路径。子进程不是沙箱，所以越权路径必须在启动前被拒绝。
def test_run_tests_rejects_paths_outside_the_workspace(tmp_path: Path) -> None:
    workspace = _repo(tmp_path)
    outside = tmp_path / "outside.txt"
    outside.write_text("secret", encoding="utf-8")
    blocked = execute_tool(
        "run_tests",
        {"paths": ["../outside.txt"]},
        workspace=workspace,
        approved_commands=set(),
        executed_shell=[],
    )
    assert blocked["ok"] is False
    assert blocked["error"] == "path_outside_workspace"
    assert outside.read_text(encoding="utf-8") == "secret"


# 防止 pytest 用 shell=True 拼命令字符串，让元字符或 PYTEST_ADDOPTS 改变实际执行的命令。
# 参数必须是列表，第一项是当前解释器，工作目录是仓库根。
def test_pytest_argv_is_not_a_shell_string(tmp_path: Path, monkeypatch: object) -> None:
    workspace = _repo(tmp_path)
    captured: dict[str, object] = {}

    class Completed:
        returncode = 0
        stdout = "1 passed"
        stderr = ""

    def fake_run(argv: list[str], **kwargs: object) -> Completed:
        captured["argv"] = argv
        captured["shell"] = kwargs.get("shell")
        captured["cwd"] = kwargs.get("cwd")
        env = kwargs.get("env")
        assert isinstance(env, dict)
        assert "PYTEST_ADDOPTS" not in env
        return Completed()

    monkeypatch.setattr("coding_agent.testing.subprocess.run", fake_run)  # type: ignore[attr-defined]
    result = run_pytest(workspace)
    argv = captured["argv"]
    assert result.passed is True
    assert captured["shell"] is False
    assert isinstance(argv, list)
    assert argv[0] == sys.executable
    assert argv[1:3] == ["-m", "pytest"]
    assert captured["cwd"] == workspace.root
