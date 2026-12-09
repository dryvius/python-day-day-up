# 学习路线：文档质量检查（只读仓库，不访问网络，不安装依赖）。
# 检查围栏是否按同样长度的反引号闭合、相对链接是否指向仓库内的文件、示例命令里的仓库路径是否存在。
# 后加的专题和 Project 7～9 还要保留已经公布的章节标题。
# 教学代码片段不要求能单独编译。练习页里「请新建」的路径也不要求已经存在。
# 不核对标题锚点，也不把三个项目合成一个包。

"""Check Markdown fences, internal links, and example command paths."""

from __future__ import annotations

import re
import sys
from pathlib import Path
from urllib.parse import unquote

# `[` 前面必须不是标识符。否则 registry[name](**args) 会被当成链接。
LINK_RE = re.compile(r"(?<![\w])!?\[[^\]]*\]\(([^)]+)\)")
PATH_RE = re.compile(
    r"(?<![\w.@])((?:\.{1,2}/|docs/|exercises/|playground/|interview/|scripts/)[^\s`'\"|#;<>]+)"
)
COMMAND_RE = re.compile(r"^(?:\$\s+|%\s+|>\s+)?(?:python3?|pytest|pip)\b")
SHELL_LANGS = {"", "bash", "sh", "shell", "console", "zsh", "powershell", "text", "cmd"}
LATER_TOPICS = {
    "docs/topics/long-running-agents.md",
    "docs/topics/multi-agent.md",
    "docs/topics/agent-infrastructure.md",
    "docs/topics/personal-agent.md",
    "docs/topics/agent-evaluation.md",
}
LATER_HEADINGS = ("学习目标", "核心概念", "为什么", "怎么做", "最小示例", "易错", "自检", "导航")
PROJECT_DOCS = {
    "docs/projects/07-coding-agent.md",
    "docs/projects/08-skill-mcp.md",
    "docs/projects/09-browser-research-agent.md",
    "docs/projects/10-personal-agent-platform.md",
}
PROJECT_HEADINGS = ("项目目标", "建议目录", "起步建议", "里程碑", "验收", "常见易错", "延伸", "导航")


def _posix(path: Path) -> str:
    return path.as_posix()


def markdown_files(root: Path) -> list[Path]:
    """Course pages plus the root README. Skip dependency folders."""
    found = []
    if (root / "README.md").is_file():
        found.append(root / "README.md")
    for folder in ("docs", "exercises"):
        base = root / folder
        if base.is_dir():
            found.extend(path for path in base.rglob("*.md") if path.is_file())
    return sorted(found)


def _fence_lang(info: str) -> str:
    token = info.strip().split(" ", 1)[0].lower() if info.strip() else ""
    return token


def _looks_like_target(dest: str) -> bool:
    lowered = dest.lower()
    if lowered.startswith(("http://", "https://", "mailto:", "irc:", "#", "/")):
        return True
    if dest.startswith("."):
        return True
    return "/" in dest or dest.endswith(".md")


def _link_target(raw: str) -> str | None:
    dest = raw.strip()
    if not dest:
        return None
    if dest.startswith("<") and ">" in dest:
        dest = dest[1 : dest.index(">")]
    else:
        dest = dest.split()[0]
    dest = unquote(dest).replace("\\", "/")
    if not _looks_like_target(dest):
        return None
    if dest.startswith(("#", "http://", "https://", "mailto:", "irc:")):
        return None
    return dest.split("#", 1)[0].split("?", 1)[0]


def _fence_marker(stripped: str) -> tuple[int, str] | None:
    """Return backtick length and the info string. Closing fences have an empty info string."""
    if not stripped.startswith("`"):
        return None
    count = 0
    for char in stripped:
        if char != "`":
            break
        count += 1
    if count < 3:
        return None
    info = stripped[count:].strip()
    if "`" in info:
        return None
    return count, info


def _inside_repo(root: Path, path: Path) -> bool:
    try:
        path.resolve().relative_to(root.resolve())
    except ValueError:
        return False
    return True


def _command_token(raw: str) -> str:
    token = raw.rstrip(").,;:`）】")
    if token.startswith(("'", '"')) and token.endswith(("'", '"')) and len(token) > 1:
        token = token[1:-1]
    return token


def _claims_repo_path(token: str) -> bool:
    """Only paths written from the repository root are course entry points."""
    normalized = token[2:] if token.startswith("./") else token
    return normalized.startswith(("playground/", "docs/", "exercises/", "interview/", "scripts/"))


def _path_exists(root: Path, cwd: Path, token: str) -> bool:
    if any(mark in token for mark in ("*", "$", "{", "}", "<", ">")):
        return True
    relative = Path(token)
    if relative.is_absolute():
        return False
    candidates = [cwd / relative, root / relative]
    return any(candidate.exists() and _inside_repo(root, candidate) for candidate in candidates)


def _heading_texts(text: str) -> list[str]:
    titles: list[str] = []
    in_fence = False
    fence_length = 0
    for line in text.splitlines():
        stripped = line.strip()
        marker = _fence_marker(stripped)
        if marker is not None:
            count, info = marker
            if not in_fence:
                in_fence = True
                fence_length = count
                continue
            if count >= fence_length and info == "":
                in_fence = False
                fence_length = 0
            continue
        if in_fence or not stripped.startswith("#"):
            continue
        marks, _, title = stripped.partition(" ")
        if marks and set(marks) == {"#"} and title:
            titles.append(title.strip())
    return titles


def check_file(root: Path, path: Path) -> tuple[list[str], set[str]]:
    """Return errors and the relative Markdown targets linked from this file."""
    errors: list[str] = []
    linked: set[str] = set()
    text = path.read_text(encoding="utf-8")
    rel = _posix(path.relative_to(root))
    titles = _heading_texts(text)
    required: tuple[str, ...] = ()
    if rel in LATER_TOPICS:
        required = LATER_HEADINGS
    elif rel in PROJECT_DOCS:
        required = PROJECT_HEADINGS
    for title in required:
        if not any(title in heading for heading in titles):
            errors.append(f"{rel}: missing heading {title}")

    in_fence = False
    lang = ""
    fence_length = 0
    fence_start = 0
    # 练习页会让学习者新建还不存在的路径。只核对本仓库文档里的示例命令。
    check_commands = not rel.startswith("exercises/")
    for lineno, line in enumerate(text.splitlines(), start=1):
        stripped = line.strip()
        marker = _fence_marker(stripped)
        if marker is not None:
            count, info = marker
            if not in_fence:
                in_fence = True
                fence_length = count
                lang = _fence_lang(info)
                fence_start = lineno
                continue
            if count >= fence_length and info == "":
                in_fence = False
                lang = ""
                fence_length = 0
            continue
        if not in_fence:
            for match in LINK_RE.finditer(line):
                target = _link_target(match.group(1))
                if target is None or not target:
                    continue
                destination = (path.parent / target).resolve()
                if not _inside_repo(root, destination):
                    errors.append(f"{rel}:{lineno}: link leaves the repo ({target})")
                    continue
                if not destination.exists():
                    errors.append(f"{rel}:{lineno}: missing link target {target}")
                    continue
                if destination.suffix == ".md":
                    linked.add(_posix(destination.relative_to(root)))
            continue
        if not check_commands or lang not in SHELL_LANGS or not COMMAND_RE.match(stripped):
            continue
        for match in PATH_RE.finditer(stripped):
            token = _command_token(match.group(1))
            # 省略号是示意，不是一条可以执行的路径。
            if not token or "..." in token or not _claims_repo_path(token):
                continue
            if not _path_exists(root, root, token):
                errors.append(f"{rel}:{lineno}: command path does not exist ({token})")
    if in_fence:
        errors.append(f"{rel}:{fence_start}: unclosed code fence")
    return errors, linked


def missing_catalog_pages(root: Path, linked: set[str]) -> list[str]:
    """Pages under docs/ and exercises/ that the root README never reaches."""
    missing = []
    for path in markdown_files(root):
        rel = _posix(path.relative_to(root))
        if rel == "README.md":
            continue
        if rel not in linked:
            missing.append(rel)
    return missing


def check_root(root: Path) -> list[str]:
    """Check one repository. An empty error list means the course pages are consistent."""
    errors: list[str] = []
    seen: set[str] = set()
    queue = ["README.md"]
    reachable: set[str] = set()
    while queue:
        rel = queue.pop(0)
        if rel in seen:
            continue
        seen.add(rel)
        path = root / rel
        if not path.is_file():
            errors.append(f"README.md: missing catalog page {rel}")
            continue
        file_errors, linked = check_file(root, path)
        errors.extend(file_errors)
        reachable.add(rel)
        for target in sorted(linked):
            if target not in seen:
                queue.append(target)
    for rel in missing_catalog_pages(root, reachable):
        errors.append(f"catalog: {rel} is not linked from README.md")
    return errors


def main() -> int:
    root = Path(__file__).resolve().parent.parent
    errors = check_root(root)
    if errors:
        for item in errors:
            print(item)
        print(f"{len(errors)} documentation error(s)")
        return 1
    print("docs check passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
