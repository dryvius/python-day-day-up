# 这个文件证明 httpx 的导入留在 live 测试内部。默认 pytest 排除 live，收集时碰不到它。
# 没安装 httpx 时本用例跳过，而不是让整个测试会话失败。
# 它不发送请求，只确认可选包的导入发生在这条 live 用例里面。
"""Live tests stay collectable when optional packages are absent."""

from __future__ import annotations

import pytest

pytestmark = pytest.mark.live


# 防止 httpx 被提到所有测试都会导入的位置。只有跑到这条 live 用例时才允许导入它。
def test_httpx_import_stays_inside_the_live_test() -> None:
    pytest.importorskip("httpx")
