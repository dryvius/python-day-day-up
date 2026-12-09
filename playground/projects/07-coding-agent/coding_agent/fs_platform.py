# 这个文件在学：打开工作区文件时尽量不跟随最后一层符号链接。
# POSIX 用目录描述符加 O_NOFOLLOW；Windows 没有这两项，只能先 lstat 再打开。
# 两条路径都不能防止本机其他进程在同一目录里抢跑，这里不声称有容器沙箱。
# 它不决定哪些相对路径合法，那是 Workspace 的职责。

"""Open a workspace file without following the final symlink.

POSIX uses a directory file descriptor and ``O_NOFOLLOW``. Windows has no
``dir_fd`` or ``O_NOFOLLOW``, so it lstats the leaf and then opens it. Neither
path is a guarantee against a local process racing the same directory.
"""

from __future__ import annotations

import errno
import os
import stat
from pathlib import Path


# 文件系统守卫自己的失败码，例如符号链接、类型不对或打不开。
class FilesystemGuardError(Exception):
    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


# 既看 Unix 的符号链接位，也看 Windows 的重解析点，避免漏掉一种链接。
def is_symlink_stat(info: os.stat_result) -> bool:
    if stat.S_ISLNK(info.st_mode):
        return True
    attributes = getattr(info, "st_file_attributes", 0)
    marker = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0)
    return bool(marker and attributes & marker)


# 打开一个普通文件并返回描述符。调用方负责关闭；这里拒绝已存在的链接和非普通文件。
def open_regular(parent: Path, name: str, *, write: bool, create: bool) -> int:
    """Return an fd for a regular file. The caller closes it."""
    _reject_existing_irregular(parent / name)
    if os.name == "posix":
        return _open_posix(parent, name, write=write, create=create)
    return _open_windows(parent, name, write=write, create=create)


def _reject_existing_irregular(leaf: Path) -> None:
    try:
        info = os.lstat(leaf)
    except FileNotFoundError:
        return
    if is_symlink_stat(info):
        raise FilesystemGuardError("symlink_not_allowed")  # 工作区拒绝符号链接
    if not stat.S_ISREG(info.st_mode):
        raise FilesystemGuardError("unsupported_file_type")


# 从已打开的描述符里读完指定长度。描述符指向的是打开时那个文件。
def read_all(fd: int, size: int) -> bytes:
    if size <= 0:
        return b""
    chunks: list[bytes] = []
    remaining = size
    while remaining:
        block = os.read(fd, remaining)
        if not block:
            break
        chunks.append(block)
        remaining -= len(block)
    return b"".join(chunks)


# 把字节写进已打开的描述符，直到写完。写不进去就当作打开失败。
def write_all(fd: int, data: bytes) -> None:
    view = memoryview(data)
    while view:
        written = os.write(fd, view)
        if written <= 0:
            raise FilesystemGuardError("file_open_failed")
        view = view[written:]


# 确认描述符仍是普通文件，且和路径上看到的不是两个不同对象。
def check_regular(fd: int, leaf: Path) -> os.stat_result:
    info = os.fstat(fd)
    if not stat.S_ISREG(info.st_mode):
        raise FilesystemGuardError("unsupported_file_type")
    try:
        looked = os.lstat(leaf)
    except FileNotFoundError:
        return info
    if is_symlink_stat(looked):
        raise FilesystemGuardError("symlink_not_allowed")  # 打开之后路径若变成链接，仍然拒绝
    if info.st_ino and looked.st_ino and info.st_ino != looked.st_ino:
        raise FilesystemGuardError("file_identity_changed")
    return info


def _open_posix(parent: Path, name: str, *, write: bool, create: bool) -> int:
    flags = os.O_RDONLY
    if hasattr(os, "O_DIRECTORY"):
        flags |= os.O_DIRECTORY
    flags |= getattr(os, "O_NOFOLLOW", 0)
    flags |= getattr(os, "O_CLOEXEC", 0)
    try:
        dir_fd = os.open(parent, flags)
    except OSError as exc:
        raise _translate(exc) from exc
    try:
        leaf_flags = _leaf_flags(write=write, create=create)
        try:
            return os.open(name, leaf_flags, 0o644, dir_fd=dir_fd)
        except OSError as exc:
            raise _translate(exc) from exc
    finally:
        os.close(dir_fd)


def _open_windows(parent: Path, name: str, *, write: bool, create: bool) -> int:
    leaf = parent / name
    try:
        info = os.lstat(leaf)
    except FileNotFoundError:
        info = None
    if info is not None and is_symlink_stat(info):
        raise FilesystemGuardError("symlink_not_allowed")  # Windows 没有 O_NOFOLLOW，只能先拒绝链接再打开
    try:
        return os.open(leaf, _leaf_flags(write=write, create=create), 0o644)
    except OSError as exc:
        raise _translate(exc) from exc


def _leaf_flags(*, write: bool, create: bool) -> int:
    flags = getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_CLOEXEC", 0)
    if write:
        flags |= os.O_WRONLY | os.O_TRUNC
        if create:
            flags |= os.O_CREAT
        return flags
    return flags | os.O_RDONLY


def _translate(exc: OSError) -> FilesystemGuardError:
    if exc.errno == errno.ENOENT:
        return FilesystemGuardError("not_found")
    if exc.errno == errno.ELOOP:
        return FilesystemGuardError("symlink_not_allowed")
    if exc.errno in (errno.EACCES, errno.EPERM):
        return FilesystemGuardError("permission_denied")
    return FilesystemGuardError("file_open_failed")
