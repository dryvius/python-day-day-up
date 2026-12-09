# 这个文件在学：同一套浏览器动作可以接到无头 Chromium，但研究循环默认仍用假浏览器。
# 导入本模块不会导入 Playwright；真正构造浏览器时才在函数内部加载。
# 跳转后还会再看最终网址，避免被转到允许名单之外。
# 它不解析 DNS 重绑定，也不把浏览器进程当成容器沙箱。
# 敏感动作在这里直接要求人工，不会自动点击登录、发帖、购买或删除。

"""Sync Playwright adapter. Importing this module does not import Playwright."""

from __future__ import annotations

from typing import Any

from browser_agent.browser import SENSITIVE_ACTIONS, url_allowed


# 无头 Chromium 适配器。research 默认不使用它，除非调用方自己传进来。
class PlaywrightBrowser:
    """Headless Chromium behind BrowserController. research() still uses FakeBrowser."""

    def __init__(self) -> None:
        sync_playwright = _sync_playwright()
        self._playwright: Any = sync_playwright().start()
        self._browser: Any = self._playwright.chromium.launch(headless=True)
        self._page: Any = self._browser.new_page()
        self.mutated = False
        self._closed = False

    # 打开网址。字符串不在允许名单，或最终地址离开名单，都记为拦截。
    def goto(self, url: str) -> dict[str, str]:
        if not url_allowed(url):
            return {"status": "blocked_host", "url": url}
        try:
            response = self._page.goto(url, wait_until="domcontentloaded", timeout=20000)
        except Exception:
            return {"status": "load_failed", "url": url}
        final = str(self._page.url)
        if not url_allowed(final):
            return {"status": "blocked_host", "url": final}  # 只复查网址字符串，不声称能挡住 DNS 重绑定
        if response is None or int(response.status) >= 400:
            return {"status": "load_failed", "url": final}
        title = str(self._page.title())
        if not str(self._page.inner_text("body")).strip():
            return {"status": "empty", "url": final, "title": title}
        return {"status": "ok", "url": final, "title": title}

    # 点击选择器。敏感词不会真的点下去，而是要求人工。
    def click(self, selector: str) -> dict[str, str]:
        if selector in SENSITIVE_ACTIONS:
            return {"status": "needs_human", "url": self._url(), "action": selector}
        try:
            self._page.click(selector, timeout=2000)
        except Exception:
            return {"status": "element_missing", "url": self._url(), "action": selector}
        return {"status": "ok", "url": self._url(), "action": selector}

    # 向选择器填字。敏感位置同样停在需要人工，不会自动提交。
    def type(self, selector: str, text: str) -> dict[str, str]:
        if selector in SENSITIVE_ACTIONS:
            return {"status": "needs_human", "url": self._url(), "action": selector}
        try:
            self._page.locator(selector).fill(text, timeout=2000)
        except Exception:
            return {"status": "element_missing", "url": self._url(), "action": "type"}
        return {"status": "ok", "url": self._url(), "action": "type"}

    # 用滚轮移动页面。方向不是向上时向下滚一截。
    def scroll(self, direction: str) -> dict[str, str]:
        delta = 400 if direction != "up" else -400
        self._page.mouse.wheel(0, delta)
        return {"status": "ok", "url": self._url(), "action": "scroll", "detail": direction}

    # 截取一张 PNG。返回的是字节，不是字典；没有页面时是空字节。
    def screenshot(self) -> bytes:
        if not self._url():
            return b""
        shot = self._page.screenshot(type="png")
        return bytes(shot)  # 截图是字节不是字典

    # 读取当前地址、标题和正文纯文本。空白页时地址和标题为空。
    def get_page_content(self) -> dict[str, str]:
        url = self._url()
        if not url:
            return {"url": "", "title": "", "text": ""}
        return {
            "url": url,
            "title": str(self._page.title()),
            "text": str(self._page.inner_text("body")),
        }

    # 关闭浏览器进程。重复调用不会再次关闭。
    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        self._browser.close()
        self._playwright.stop()

    def _url(self) -> str:
        url = str(self._page.url)
        if url == "about:blank":
            return ""
        return url


def _sync_playwright() -> Any:
    from playwright.sync_api import sync_playwright

    return sync_playwright
