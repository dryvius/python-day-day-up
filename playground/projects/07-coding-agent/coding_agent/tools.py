# 这个文件在学：模型点名的工具在这里落地，读、写、跑测试、申请 shell 各走各的检查。
# 写文件只允许少数后缀，并留下前后差异，方便人看出改了什么。
# 它只做分发，不自己批准命令；危险命令要到 shell 模块才会被挡住。
# 它不保存会话，也不调用模型。

from __future__ import annotations

import difflib
from pathlib import Path

from coding_agent.approval import ApprovalBroker
from coding_agent.testing import run_pytest
from coding_agent.workspace import Workspace, WorkspaceError

WRITE_SUFFIXES = {".py", ".md", ".txt", ".json"}
DANGEROUS_WORDS = {"rm", "del", "format", "shutdown", "curl", "wget", "powershell"}


# 用统一差异格式记下改写前后的文本，方便轨迹里看到“改了哪几行”。
def make_patch(relative: str, before: str, after: str) -> str:
    return "".join(
        difflib.unified_diff(
            before.splitlines(keepends=True),
            after.splitlines(keepends=True),
            fromfile=f"a/{relative}",
            tofile=f"b/{relative}",
        )
    )


# 粗看命令像不像危险：出现管道、重定向，或命中删除、下载一类词，就判为危险。
def is_dangerous(command: str) -> bool:
    if any(char in command for char in ";|&><\n"):
        return True
    words = set(command.lower().split())
    return bool(words & DANGEROUS_WORDS)


# 按工具名把参数交给对应动作。不认识的名字返回失败，不会猜一个默认行为。
def execute_tool(
    name: str,
    args: dict[str, object],
    *,
    workspace: Workspace,
    approved_commands: set[str],
    executed_shell: list[str],
    broker: ApprovalBroker | None = None,
    tool_call_id: str = "",
) -> dict[str, object]:
    if name == "read_file":
        return _read(workspace, str(args.get("path") or ""))
    if name == "write_file":
        return _write(workspace, str(args.get("path") or ""), str(args.get("content") or ""))
    if name == "run_tests":
        return _run_tests(workspace, args)
    if name == "shell":
        raw_approval = args.get("approval_id")
        approval_id = raw_approval if isinstance(raw_approval, str) and raw_approval else None
        return _shell(
            str(args.get("command") or ""),
            workspace=workspace,
            approved_commands=approved_commands,
            executed_shell=executed_shell,
            broker=broker,
            approval_id=approval_id,
            tool_call_id=tool_call_id,
        )
    return {"ok": False, "error": "unknown_tool"}


def _read(workspace: Workspace, relative: str) -> dict[str, object]:
    try:
        text = workspace.read_text(relative)
    except WorkspaceError as exc:
        return {"ok": False, "error": str(exc)}
    return {"ok": True, "preview": text[:500], "output": text[:500]}


def _write(workspace: Workspace, relative: str, content: str) -> dict[str, object]:
    suffix = Path(relative).suffix.lower()
    if suffix not in WRITE_SUFFIXES:
        return {"ok": False, "error": "suffix_not_allowed"}
    try:
        before = _existing_text(workspace, relative)
        audit = workspace.write_text(relative, content)
    except WorkspaceError as exc:
        return {"ok": False, "error": str(exc)}
    return {
        "ok": True,
        "patch": make_patch(relative, before, content),
        "preview": content[:120],
        "path": audit["path"],
        "byte_count": audit["byte_count"],
        "created": audit["created"],
    }


def _existing_text(workspace: Workspace, relative: str) -> str:
    try:
        return workspace.read_text(relative)
    except WorkspaceError as exc:
        if str(exc) == "not_found":
            return ""
        raise


def _run_tests(workspace: Workspace, args: dict[str, object]) -> dict[str, object]:
    raw_paths = args.get("paths")
    paths: list[str] = []
    if isinstance(raw_paths, str) and raw_paths:
        paths = [raw_paths]
    elif isinstance(raw_paths, list):
        paths = [str(item) for item in raw_paths if str(item)]
    resolved: list[str] = []
    for relative in paths:
        try:
            resolved.append(str(workspace.resolve(relative)))
        except WorkspaceError as exc:
            return {"ok": False, "error": str(exc), "output": "", "preview": ""}
    result = run_pytest(workspace, resolved)
    output = result.stdout
    if result.stderr:
        output = f"{output}\n{result.stderr}".strip()
    body: dict[str, object] = {
        "ok": result.passed,
        "output": output,
        "preview": output[:500],
        "exit_code": result.exit_code,
        "duration_ms": result.duration_ms,
        "timed_out": result.timed_out,
    }
    if not result.passed:
        body["error"] = result.error or "tests_failed"
    return body


def _shell(
    command: str,
    *,
    workspace: Workspace,
    approved_commands: set[str],
    executed_shell: list[str],
    broker: ApprovalBroker | None,
    approval_id: str | None,
    tool_call_id: str,
) -> dict[str, object]:
    from coding_agent.shell import execute_shell

    # 没有宿主 Broker 时不能凭一个 approval_id 执行。旧测试不传编号，仍各自新建一条记录。
    if broker is None:
        if approval_id is not None:
            return {
                "ok": False,
                "error": "unknown_approval",
                "output": "",
                "preview": "",
                "approval_id": approval_id,
                "approval_status": "unknown",
                "exit_code": None,
                "duration_ms": 0,
                "timed_out": False,
            }
        broker = ApprovalBroker()
    return execute_shell(
        command,
        workspace=workspace,
        broker=broker,
        approved_commands=approved_commands,
        executed_shell=executed_shell,
        approval_id=approval_id,
        tool_call_id=tool_call_id,
    )
