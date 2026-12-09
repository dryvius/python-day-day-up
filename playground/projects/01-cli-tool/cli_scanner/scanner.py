# 这里只做“扫目录、数行数”，不读命令行参数，也不配置日志。
# 这样同一套规则既能被命令行调用，也能被别的 Python 代码直接调用。
# 扫描结果一旦返回就不可改，避免调用方不小心把统计数字改掉。
# 会跳过 .git、虚拟环境和缓存目录，否则依赖和历史文件会把行数撑得没有意义。
"""Pure directory-scanning logic with no CLI or logging concerns."""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import asdict, dataclass
from pathlib import Path

DEFAULT_EXTENSIONS = frozenset({"md", "py"})
SKIPPED_DIRECTORIES = frozenset({".git", ".venv", "__pycache__"})


# 所有“这次扫描本身不成立”的错误都继承它，调用方只需捕获这一个基类。
class ScanError(Exception):
    """Base error raised for an invalid scan request."""


# 路径不存在是最常见的一种扫描错误，单独成类是为了和读文件失败区分开。
class ScanPathNotFoundError(ScanError):
    """Raised when the requested path does not exist."""


# 某一种扩展名的小计：多少个文件、多少行、多少空行。数字在循环里累加，最后才装进这个不可变对象。
@dataclass(frozen=True, slots=True)
class ExtensionStats:
    files: int = 0
    lines: int = 0
    blank_lines: int = 0


# 一次扫描的总结果。frozen 表示返回之后不能再改字段，调用方拿到的是一份快照。
@dataclass(frozen=True, slots=True)
class ScanResult:
    path: str
    files: int
    lines: int
    blank_lines: int
    by_extension: dict[str, ExtensionStats]

    # 转成普通字典，json.dumps 才能直接序列化；dataclass 本身不能当 JSON 用。
    def to_dict(self) -> dict[str, object]:
        """Return a JSON-serializable representation."""
        return asdict(self)


# 把 ".PY"、" py " 都收成 "py"。大小写和多余的点不应该让同一个扩展名被算成两种。
# 收完是空字符串的项丢掉，避免用户多写一个逗号时冒出一个空白扩展名。
def normalize_extensions(extensions: set[str] | frozenset[str]) -> frozenset[str]:
    """Normalize extension names to lowercase values without leading dots."""
    return frozenset(
        extension.strip().lower().removeprefix(".")
        for extension in extensions
        if extension.strip().removeprefix(".")
    )


# 路径如果本身就是文件，只判断它自己，不再往下走。
# 目录则递归所有后代；路径里任何一段是 .git / .venv / __pycache__ 都跳过。
def _iter_files(path: Path, extensions: frozenset[str]) -> Iterator[Path]:
    if path.is_file():
        if path.suffix.lower().removeprefix(".") in extensions:
            yield path
        return

    for candidate in path.rglob("*"):
        # rglob 不会自动避开这些目录，所以要看整条路径的每一段，而不只看文件名。
        if any(part in SKIPPED_DIRECTORIES for part in candidate.parts):
            continue
        if candidate.is_file() and candidate.suffix.lower().removeprefix(".") in extensions:
            yield candidate


# 扫描一个文件或目录，返回合计以及按扩展名拆开的统计。
# 默认只看 md 和 py；调用方传入的扩展名会先规范化，再拿去匹配。
def scan_path(
    path: str | Path,
    extensions: set[str] | frozenset[str] = DEFAULT_EXTENSIONS,
) -> ScanResult:
    """Scan a file or directory and return aggregate text statistics."""
    # expanduser 把 "~" 展开成用户主目录，否则这个路径会被当成当前目录下的字面文件夹。
    root = Path(path).expanduser()
    if not root.exists():
        raise ScanPathNotFoundError(f"路径不存在：{root}")

    normalized_extensions = normalize_extensions(extensions)
    # ExtensionStats 不可变，循环里先用普通列表累加 [文件数, 行数, 空行数]，结束再装回去。
    mutable_stats: dict[str, list[int]] = {}
    total_files = total_lines = total_blank_lines = 0

    for file_path in _iter_files(root, normalized_extensions):
        with file_path.open("r", encoding="utf-8") as file:
            lines = file.readlines()
        extension = file_path.suffix.lower().removeprefix(".")
        # strip 之后什么都不剩，就算空行（只有空格或换行的行也算）。
        blank_lines = sum(not line.strip() for line in lines)
        extension_stats = mutable_stats.setdefault(extension, [0, 0, 0])
        extension_stats[0] += 1
        extension_stats[1] += len(lines)
        extension_stats[2] += blank_lines
        total_files += 1
        total_lines += len(lines)
        total_blank_lines += blank_lines

    # 按扩展名排序，输出顺序不跟着文件系统的遍历顺序变，重复运行结果才稳定。
    by_extension = {
        extension: ExtensionStats(*values)
        for extension, values in sorted(mutable_stats.items())
    }
    return ScanResult(
        path=str(root),
        files=total_files,
        lines=total_lines,
        blank_lines=total_blank_lines,
        by_extension=by_extension,
    )
