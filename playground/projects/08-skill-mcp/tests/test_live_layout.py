# 这个文件在学：可选的联网测试在被 import 时，不能去加载 httpx 或 playwright。
# 这样没装这些包的人，默认 pytest 收集测试时也不会失败。
# 真正用到可选包的 import 必须写在测试函数里面，而不是文件顶部。

from __future__ import annotations

import ast
import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FORBIDDEN = {"httpx", "playwright"}


# 用语法树看 tests/live 里每个测试文件的顶层 import，确认没有 httpx 和 playwright。
def test_live_modules_do_not_import_optional_packages_at_import_time() -> None:
    live = ROOT / "tests" / "live"
    modules = sorted(live.glob("test_*.py"))
    assert modules
    for path in modules:
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in tree.body:
            names = _imported_roots(node)
            assert names.isdisjoint(FORBIDDEN), path.name


# 假装系统里没有这两个包，再真正 import 每个 live 测试文件，收集阶段仍应成功。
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
