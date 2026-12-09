# 这个文件证明读和写不跟随符号链接，超大文件、删除、管道和不可读文件都会被拒绝。
# 写文件的审计只记路径、字节数和是否新建，这些字段里不能再抄一份正文。
# 默认不访问网络，工具调用都作用在临时目录里的本地文件上。
from __future__ import annotations

import os
from pathlib import Path

import pytest

from coding_agent import CodingAgent, Workspace, execute_tool
from coding_agent.workspace import MAX_FILE_BYTES, WorkspaceError


def _repo(tmp_path: Path) -> Workspace:
    root = tmp_path / "repo"
    workspace = Workspace(root)
    (root / "README.md").write_text("project readme", encoding="utf-8")
    return workspace


def _symlink(target: Path, link: Path) -> None:
    try:
        os.symlink(target, link)
    except OSError as exc:
        pytest.skip(f"symlink privilege unavailable: {exc}")


# 防止通过符号链接读到仓库外的内容，或顺着链接把仓库内的原文件改掉。
def test_symlink_read_and_write_do_not_follow(tmp_path: Path) -> None:
    workspace = _repo(tmp_path)
    outside = tmp_path / "outside.txt"
    outside.write_text("secret", encoding="utf-8")
    _symlink(outside, workspace.root / "link.txt")
    read = execute_tool(
        "read_file",
        {"path": "link.txt"},
        workspace=workspace,
        approved_commands=set(),
        executed_shell=[],
    )
    assert read["error"] == "symlink_not_allowed"
    assert outside.read_text(encoding="utf-8") == "secret"

    inside = workspace.root / "notes.txt"
    inside.write_text("keep", encoding="utf-8")
    _symlink(inside, workspace.root / "alias.txt")
    written = execute_tool(
        "write_file",
        {"path": "alias.txt", "content": "changed"},
        workspace=workspace,
        approved_commands=set(),
        executed_shell=[],
    )
    assert written["error"] == "symlink_not_allowed"
    assert inside.read_text(encoding="utf-8") == "keep"


# 防止超限内容被写进新文件，或超限的已有文件被整段读进代理。
def test_oversize_read_and_write_are_rejected(tmp_path: Path) -> None:
    workspace = _repo(tmp_path)
    huge = "x" * (MAX_FILE_BYTES + 1)
    blocked = execute_tool(
        "write_file",
        {"path": "notes.txt", "content": huge},
        workspace=workspace,
        approved_commands=set(),
        executed_shell=[],
    )
    assert blocked["error"] == "file_too_large"
    assert not (workspace.root / "notes.txt").exists()

    target = workspace.root / "README.md"
    target.write_bytes(b"y" * (MAX_FILE_BYTES + 1))
    read = execute_tool(
        "read_file",
        {"path": "README.md"},
        workspace=workspace,
        approved_commands=set(),
        executed_shell=[],
    )
    assert read["error"] == "file_too_large"


# 防止工作区出现删除入口后把文件真的删掉。拒绝之后原文必须还在。
def test_delete_is_refused_and_the_file_stays(tmp_path: Path) -> None:
    workspace = _repo(tmp_path)
    notes = workspace.root / "notes.txt"
    notes.write_text("keep", encoding="utf-8")
    with pytest.raises(WorkspaceError, match="delete_not_allowed"):
        workspace.refuse_delete("notes.txt")
    assert notes.read_text(encoding="utf-8") == "keep"


# 在支持命名管道的系统上，读管道必须被拒绝，避免代理卡在永远读不完的特殊文件上。
def test_special_file_is_rejected(tmp_path: Path) -> None:
    if not hasattr(os, "mkfifo"):
        pytest.skip("fifo requires POSIX")
    workspace = _repo(tmp_path)
    fifo = workspace.root / "pipe.txt"
    os.mkfifo(fifo)
    read = execute_tool(
        "read_file",
        {"path": "pipe.txt"},
        workspace=workspace,
        approved_commands=set(),
        executed_shell=[],
    )
    assert read["error"] == "unsupported_file_type"


# 在权限位真能拦住当前用户时，读失败必须是 permission_denied，不能被报成读到了内容。
def test_unreadable_file_is_permission_denied(tmp_path: Path) -> None:
    if os.name != "posix" or os.geteuid() == 0:
        pytest.skip("mode 000 does not block the current user")
    workspace = _repo(tmp_path)
    target = workspace.root / "README.md"
    target.chmod(0)
    try:
        read = execute_tool(
            "read_file",
            {"path": "README.md"},
            workspace=workspace,
            approved_commands=set(),
            executed_shell=[],
        )
    finally:
        target.chmod(0o644)
    assert read["error"] == "permission_denied"


# 防止写文件成功后轨迹里没有路径、字节数和是否新建。这些审计字段里不能再抄正文。
def test_write_audit_is_in_the_trace(tmp_path: Path) -> None:
    workspace = _repo(tmp_path)
    result = CodingAgent(workspace).run("写入说明")
    write = next(item for item in result.trace if item["name"] == "write_file")
    assert write["ok"] is True
    assert write["path"] == "notes.txt"
    assert write["byte_count"] == len("hello".encode("utf-8"))
    assert write["created"] is True
    assert "hello" not in str({key: write[key] for key in ("path", "byte_count", "created")})
