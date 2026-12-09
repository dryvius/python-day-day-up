# 这个文件在学：为什么默认测试不启动 Playwright，也不需要事先安装 httpx。
# 它读源码的语法树，看 import 写在文件最外层还是函数里面。
# browser_agent 和 tests/live 的文件顶部都不能导入 playwright 或 httpx。
# live 测试里的这两个导入必须留在函数体内。可选库被拦住时，文件仍要能导入。

from __future__ import annotations

import ast
import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FORBIDDEN = {"httpx", "playwright"}


# 逐个打开 browser_agent 的源文件，确认最外层没有 playwright 或 httpx。
def test_browser_package_does_not_import_playwright_at_import_time() -> None:
    for path in sorted((ROOT / "browser_agent").glob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in tree.body:
            names = _imported_roots(node)
            assert names.isdisjoint(FORBIDDEN), path.name


# live 目录里每个测试文件的最外层，同样不能出现这两个可选库的导入。
def test_live_modules_do_not_import_optional_packages_at_import_time() -> None:
    live = ROOT / "tests" / "live"
    modules = sorted(live.glob("test_*.py"))
    assert modules
    for path in modules:
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in tree.body:
            names = _imported_roots(node)
            assert names.isdisjoint(FORBIDDEN), path.name


# 把 playwright 和 httpx 拦成导入失败后，再执行 live 文件，收集阶段不能因此崩掉。
def test_live_modules_import_while_optional_packages_are_blocked() -> None:
    blocker = _BlockOptional()
    sys.meta_path.insert(0, blocker)
    try:
        for path in sorted((ROOT / "tests" / "live").glob("test_*.py")):
            spec = importlib.util.spec_from_file_location(f"live_check_{path.stem}", path)
            assert spec is not None and spec.loader is not None
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
    finally:
        sys.meta_path.remove(blocker)


class _BlockOptional:
    def find_spec(self, fullname: str, path: object = None, target: object = None) -> None:
        if fullname.split(".")[0] in FORBIDDEN:
            raise ImportError(fullname)
        return None


def _imported_roots(node: ast.stmt) -> set[str]:
    if isinstance(node, ast.Import):
        return {alias.name.split(".")[0] for alias in node.names}
    if isinstance(node, ast.ImportFrom) and node.module:
        return {node.module.split(".")[0]}
    return set()
