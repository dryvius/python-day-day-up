# 这个文件在学：编程助手只能碰工作区里面的普通文件，路径先折算再确认仍在根目录下。
# 工作区拒绝符号链接，也拒绝删除；把路径解析出来并不会删掉任何东西。
# 它不决定哪条命令可以跑，也不保存会话。
# 打开文件的系统调用细节在 fs_platform，这里只把失败翻译成工作区错误。

from __future__ import annotations

import os
from pathlib import Path

from coding_agent.fs_platform import (
    FilesystemGuardError,
    check_regular,
    is_symlink_stat,
    open_regular,
    read_all,
    write_all,
)

MAX_FILE_BYTES = 1_000_000


# 路径越界、符号链接、文件过大或试图删除时，用这个错误告诉上层“没做”。
class WorkspaceError(Exception):
    """Raised when a path is outside the workspace or otherwise illegal."""


# 一个根目录。所有相对路径都先钉在这个根上，再检查没有逃出去。
class Workspace:
    def __init__(self, root: Path) -> None:
        self.root = root.resolve()
        self.root.mkdir(parents=True, exist_ok=True)

    # 把相对路径变成工作区内的绝对路径。绝对路径和逃出根目录的路径直接拒绝。
    def resolve(self, relative: str) -> Path:
        raw = Path(relative)
        if relative.strip() == "" or raw.is_absolute():
            raise WorkspaceError("absolute_path")
        self._reject_symlinks(raw)
        candidate = (self.root / raw).resolve()
        if not candidate.is_relative_to(self.root):
            raise WorkspaceError("path_outside_workspace")
        return candidate

    # 读取一个普通文本文件。先打开再核对身份，避免中途被换成链接。
    def read_text(self, relative: str) -> str:
        path = self.resolve(relative)
        try:
            fd = open_regular(path.parent, path.name, write=False, create=False)
        except FilesystemGuardError as exc:
            raise WorkspaceError(exc.code) from exc
        try:
            info = self._checked(fd, path)
            if info.st_size > MAX_FILE_BYTES:
                raise WorkspaceError("file_too_large")
            data = read_all(fd, info.st_size)
        finally:
            os.close(fd)
        return data.decode("utf-8", errors="replace")

    # 写入一个普通文本文件，并回报字节数和是否新建。过大的内容在打开前就拒绝。
    def write_text(self, relative: str, content: str) -> dict[str, object]:
        data = content.encode("utf-8")
        if len(data) > MAX_FILE_BYTES:
            raise WorkspaceError("file_too_large")
        path = self.resolve(relative)
        created = not path.exists()
        path.parent.mkdir(parents=True, exist_ok=True)
        try:
            fd = open_regular(path.parent, path.name, write=True, create=True)
        except FilesystemGuardError as exc:
            raise WorkspaceError(exc.code) from exc
        try:
            self._checked(fd, path)
            write_all(fd, data)
        finally:
            os.close(fd)
        return {"path": relative, "byte_count": len(data), "created": created}

    # 明确拒绝删除。函数会先确认路径形状，然后什么都不删。
    def refuse_delete(self, relative: str) -> None:
        """Reject deletion. Resolving the path does not remove anything."""
        self.resolve(relative)
        raise WorkspaceError("delete_not_allowed")

    def _reject_symlinks(self, raw: Path) -> None:
        current = self.root
        for part in raw.parts:
            if part == "..":
                if current == self.root:
                    return
                current = current.parent
                continue
            if part in ("", "."):
                continue
            current = current / part
            try:
                info = os.lstat(current)
            except FileNotFoundError:
                return
            if is_symlink_stat(info):
                raise WorkspaceError("symlink_not_allowed")  # 工作区拒绝符号链接

    def _checked(self, fd: int, path: Path) -> os.stat_result:
        try:
            return check_regular(fd, path)
        except FilesystemGuardError as exc:
            raise WorkspaceError(exc.code) from exc
