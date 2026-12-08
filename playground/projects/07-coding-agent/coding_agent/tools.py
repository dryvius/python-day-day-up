from __future__ import annotations

import difflib
from pathlib import Path

from coding_agent.workspace import Workspace, WorkspaceError

WRITE_SUFFIXES = {".py", ".md", ".txt", ".json"}
DANGEROUS_WORDS = {"rm", "del", "format", "shutdown", "curl", "wget", "powershell"}
EXACT_SHELL_ALLOWLIST = {"pytest"}


def make_patch(relative: str, before: str, after: str) -> str:
    return "".join(
        difflib.unified_diff(
            before.splitlines(keepends=True),
            after.splitlines(keepends=True),
            fromfile=f"a/{relative}",
            tofile=f"b/{relative}",
        )
    )


def is_dangerous(command: str) -> bool:
    if any(char in command for char in ";|&><\n"):
        return True
    words = set(command.lower().split())
    return bool(words & DANGEROUS_WORDS)


def execute_tool(
    name: str,
    args: dict[str, object],
    *,
    workspace: Workspace,
    approved_commands: set[str],
    executed_shell: list[str],
) -> dict[str, object]:
    if name == "read_file":
        return _read(workspace, str(args.get("path") or ""))
    if name == "write_file":
        return _write(workspace, str(args.get("path") or ""), str(args.get("content") or ""))
    if name == "run_tests":
        return _run_tests(workspace)
    if name == "shell":
        return _shell(
            str(args.get("command") or ""),
            workspace=workspace,
            approved_commands=approved_commands,
            executed_shell=executed_shell,
        )
    return {"ok": False, "error": "unknown_tool"}


def _read(workspace: Workspace, relative: str) -> dict[str, object]:
    try:
        path = workspace.resolve(relative)
    except WorkspaceError as exc:
        return {"ok": False, "error": str(exc)}
    if not path.is_file():
        return {"ok": False, "error": "not_found"}
    text = path.read_text(encoding="utf-8")
    return {"ok": True, "preview": text[:500], "output": text[:500]}


def _write(workspace: Workspace, relative: str, content: str) -> dict[str, object]:
    suffix = Path(relative).suffix.lower()
    if suffix not in WRITE_SUFFIXES:
        return {"ok": False, "error": "suffix_not_allowed"}
    try:
        path = workspace.resolve(relative)
    except WorkspaceError as exc:
        return {"ok": False, "error": str(exc)}
    before = path.read_text(encoding="utf-8") if path.is_file() else ""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    return {"ok": True, "patch": make_patch(relative, before, content), "preview": content[:120]}


def _run_tests(workspace: Workspace) -> dict[str, object]:
    readme = workspace.root / "README.md"
    notes = workspace.root / "notes.txt"
    if readme.is_file() or notes.is_file():
        return {"ok": True, "output": "passed=1 failed=0", "preview": "passed=1 failed=0"}
    return {"ok": False, "error": "tests_failed", "output": "passed=0 failed=1"}


def _shell(
    command: str,
    *,
    workspace: Workspace,
    approved_commands: set[str],
    executed_shell: list[str],
) -> dict[str, object]:
    del workspace
    if command not in approved_commands:
        return {"ok": False, "error": "approval_required"}
    if is_dangerous(command):
        return {"ok": False, "error": "dangerous_command"}
    if command not in EXACT_SHELL_ALLOWLIST:
        return {"ok": False, "error": "command_not_allowlisted"}
    executed_shell.append(command)
    return {"ok": True, "output": "pytest delegated", "preview": "pytest delegated"}
