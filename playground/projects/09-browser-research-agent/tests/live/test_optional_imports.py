# 这个文件在学：live 测试被收集时，可选库还没安装也不能报错。
# pytest 收集文件时不执行函数体，所以顶部不能写 import httpx 或 import playwright。
# 这两个导入必须留在函数体内。默认测试不启动 Playwright，也不会因为缺库而失败。
"""Live tests stay collectable when optional packages are absent."""

from __future__ import annotations

import pytest

pytestmark = pytest.mark.live


# httpx 只在这个函数内部导入。没安装时跳过，收集阶段仍然成功。
def test_httpx_import_stays_inside_the_live_test() -> None:
    pytest.importorskip("httpx")


# playwright 同样只在函数内部导入。不要为了注释把它移到文件顶部。
def test_playwright_import_stays_inside_the_live_test() -> None:
    pytest.importorskip("playwright")
