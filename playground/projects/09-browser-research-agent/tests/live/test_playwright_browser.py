# 这个文件在学：装了 Playwright 之后，用同步接口打开一张允许的公开页。
# 默认 pytest 排除 live，所以平时不启动 Playwright。没装库时本测试会跳过。
# playwright 的导入必须留在函数体内，不能提到文件顶部。
# 本地 file 网址要被拒绝。截图是 PNG 字节，不是字典。页面未改时 mutated 为假。
"""Opens one allowlisted page with sync Playwright. The import stays inside the test."""

from __future__ import annotations

import pytest

pytestmark = pytest.mark.live


# 先拒绝 file 网址，再打开 example.com。截图应以 PNG 文件头开头，mutated 保持为假。
def test_sync_playwright_opens_the_allowlisted_page() -> None:
    pytest.importorskip("playwright")
    from browser_agent.browser import BrowserController
    from browser_agent.playwright_browser import PlaywrightBrowser

    browser: BrowserController = PlaywrightBrowser()
    try:
        blocked = browser.goto("file:///tmp/local.html")
        assert blocked["status"] == "blocked_host"
        opened = browser.goto("https://example.com/")
        assert opened["status"] == "ok"
        assert opened["url"].startswith("https://example.com")
        content = browser.get_page_content()
        assert "Example Domain" in content["title"] or "Example Domain" in content["text"]
        shot = browser.screenshot()
        assert isinstance(shot, bytes)
        assert shot.startswith(b"\x89PNG")
        assert browser.mutated is False
    finally:
        browser.close()
