# 这个文件证明 tests/live 里的模块在 import 时不会加载 httpx 或 playwright。
# 因此默认收集阶段不会因为可选包没装而失败，也不会在导入时打开网络。
# 项目默认 pytest 排除了 live 标记，可能联网或需要密钥的用例不在这轮里。
# 本文件只看语法树，并在导入钩子里拦住这两个包，自己不发请求。
from __future__ import annotations

import ast
import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FORBIDDEN = {"httpx", "playwright"}


# 防止 live 测试把 httpx、playwright 写进文件顶层 import，一收集就连带加载可选依赖。
def test_live_modules_do_not_import_optional_packages_at_import_time() -> None:
    live = ROOT / "tests" / "live"
    modules = sorted(live.glob("test_*.py"))
    assert modules
    for path in modules:
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in tree.body:
            names = _imported_roots(node)
            assert names.isdisjoint(FORBIDDEN), path.name


# 防止顶层看起来没写 import，导入过程中却立刻去加载这两个包。
# 挡住可选包之后，模块仍必须能导入完成。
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
