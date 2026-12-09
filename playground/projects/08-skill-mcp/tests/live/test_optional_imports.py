# 这个文件在学：live 测试被收集时，不能在文件顶部 import httpx。
# 需要 httpx 的检查放进测试函数，并用 importorskip 在没安装时跳过。
# 因此默认的 pytest 收集不会因为缺少可选包而失败。

"""Live tests stay collectable when optional packages are absent."""

from __future__ import annotations

import pytest

pytestmark = pytest.mark.live


# 只有跑到这个函数时才尝试 import httpx；没装就跳过，不让收集阶段报错。
def test_httpx_import_stays_inside_the_live_test() -> None:
    pytest.importorskip("httpx")
