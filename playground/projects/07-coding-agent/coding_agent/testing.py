# 这个文件在学：在工作区目录里用固定参数启动 pytest，并给输出加超时和长度上限。
# pytest 子进程不是沙箱：测试代码仍可能读工作区外的文件、访问网络或碰机器上的其他东西。
# shell=False 只是不让系统解析命令字符串，不是隔离。
# 它不批准命令，也不检查模型想跑的是不是别的程序。

"""Run pytest in a workspace subprocess.

This is a local process with a timeout and a fixed argv. It is not a sandbox:
test code can still read files outside the workspace, use the network, or touch
the rest of the machine. shell=False only skips shell parsing.
"""

from __future__ import annotations

import logging
import os
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path

from coding_agent.workspace import Workspace

logger = logging.getLogger(__name__)

_ENV_DROPS = ("PYTEST_ADDOPTS", "PYTEST_CURRENT_TEST", "PYTEST_VERSION")


# 一次测试进程的结果：过没过、退出码、截断后的输出，以及是不是超时。
@dataclass(frozen=True)
class TestResult:
    passed: bool
    exit_code: int | None
    stdout: str
    stderr: str
    duration_ms: int
    timed_out: bool
    error: str | None


# 用参数列表启动 pytest。传入的路径必须已经落在工作区里，函数会再核对一次。
def run_pytest(
    workspace: Workspace,
    paths: list[str] | None = None,
    *,
    timeout_s: float = 30.0,
    max_output_chars: int = 4_000,
    executable: str | None = None,
    module: str = "pytest",
) -> TestResult:
    """Execute pytest with a list argv. ``paths`` must already sit inside the workspace."""
    if timeout_s <= 0:
        return _empty("tests_timed_out", timed_out=True)
    targets, path_error = _targets(workspace, paths or [])
    if path_error is not None:
        return _empty(path_error)
    program = executable or sys.executable
    argv = [
        program,
        "-m",
        module,
        "--rootdir",
        str(workspace.root),
        "-p",
        "no:cacheprovider",
        "-o",
        "addopts=",
        "-q",
        "--tb=short",
        *targets,
    ]
    env = _child_env()
    logger.info("pytest start cwd=%s timeout_s=%s", workspace.root, timeout_s)
    started = time.perf_counter()
    try:
        completed = subprocess.run(
            argv,
            shell=False,  # 只跳过 shell 解析；pytest 子进程不是沙箱
            cwd=workspace.root,
            env=env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout_s,
            check=False,
        )
    except subprocess.TimeoutExpired as exc:
        duration_ms = _elapsed_ms(started)
        result = TestResult(
            passed=False,
            exit_code=None,
            stdout=_truncate(_text(exc.stdout), max_output_chars),
            stderr=_truncate(_text(exc.stderr), max_output_chars),
            duration_ms=duration_ms,
            timed_out=True,
            error="tests_timed_out",
        )
        logger.info("pytest timeout duration_ms=%s", duration_ms)
        return result
    except FileNotFoundError:
        result = _empty("interpreter_missing", duration_ms=_elapsed_ms(started))
        logger.info("pytest interpreter missing")
        return result
    duration_ms = _elapsed_ms(started)
    stdout = _truncate(completed.stdout or "", max_output_chars)
    stderr = _truncate(completed.stderr or "", max_output_chars)
    error = _classify(completed.returncode, stderr, module)
    result = TestResult(
        passed=error is None,
        exit_code=completed.returncode,
        stdout=stdout,
        stderr=stderr,
        duration_ms=duration_ms,
        timed_out=False,
        error=error,
    )
    logger.info(
        "pytest finish exit_code=%s error=%s duration_ms=%s",
        result.exit_code,
        result.error,
        result.duration_ms,
    )
    return result


def _targets(workspace: Workspace, paths: list[str]) -> tuple[list[str], str | None]:
    if not paths:
        return [str(workspace.root)], None
    targets: list[str] = []
    for raw in paths:
        candidate = Path(raw)
        if not candidate.is_absolute():
            candidate = workspace.root / candidate
        try:
            resolved = candidate.resolve()
        except OSError:
            return [], "path_outside_workspace"
        if resolved != workspace.root and not resolved.is_relative_to(workspace.root):
            return [], "path_outside_workspace"
        targets.append(str(resolved))
    return targets, None


def _classify(exit_code: int, stderr: str, module: str) -> str | None:
    if exit_code == 0:
        return None
    missing = f"No module named {module}"
    if missing in stderr:
        return "pytest_unavailable"
    return "tests_failed"


def _child_env() -> dict[str, str]:
    env = os.environ.copy()
    for key in _ENV_DROPS:
        env.pop(key, None)
    env["PYTEST_DISABLE_PLUGIN_AUTOLOAD"] = "1"
    return env


def _empty(error: str, *, timed_out: bool = False, duration_ms: int = 0) -> TestResult:
    return TestResult(
        passed=False,
        exit_code=None,
        stdout="",
        stderr="",
        duration_ms=duration_ms,
        timed_out=timed_out,
        error=error,
    )


def _elapsed_ms(started: float) -> int:
    return max(0, int((time.perf_counter() - started) * 1000))


def _text(value: object) -> str:
    if value is None:
        return ""
    if isinstance(value, bytes):
        return value.decode("utf-8", errors="replace")
    return str(value)


def _truncate(text: str, limit: int) -> str:
    if len(text) <= limit:
        return text
    marker = "\n...[truncated]"
    keep = max(0, limit - len(marker))
    return text[:keep] + marker
