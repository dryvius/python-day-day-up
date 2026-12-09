# 这个文件在学：内存浏览器 FakeBrowser 怎么打开页面、点击、输入和滚动。
# Browser 这个旧名字仍指向 FakeBrowser。页面事先放在字典里，不解析 DNS。
# 默认测试不启动 Playwright。截图返回的是字节，不是带标题的字典。
# 这里的字节是正文哈希，不是 PNG。未批准的敏感输入不会把 mutated 设为真。

from browser_agent import Browser, FakeBrowser, public_pages
from browser_agent.browser import BrowserController


# 走一遍打开、点击、读正文、截图、输入、滚动和关闭。截图是字节不是字典。
# 普通输入不改正文。登录框未批准时 mutated 为假，密码也不会出现在审计里。
def test_memory_browser_keeps_the_old_name_and_action_table() -> None:
    browser: BrowserController = FakeBrowser(public_pages())
    assert Browser is FakeBrowser
    opened = browser.goto("https://example.com/docs")
    assert opened["status"] == "ok"
    clicked = browser.click("open_section")
    assert clicked["status"] == "ok"
    assert clicked["detail"] == "Section: keep the current user goal."
    content = browser.get_page_content()
    assert content["title"] == "Docs"
    assert content["text"] == "Token budget is the window limit."

    shot = browser.screenshot()
    assert isinstance(shot, bytes)
    assert shot != b""
    assert b"Token budget" not in shot

    typed = browser.type("open_section", "hello")
    assert typed["status"] == "unchanged"
    assert browser.get_page_content()["text"] == "Token budget is the window limit."
    secret = browser.type("login", "p@ss")
    assert secret["status"] == "needs_human"
    assert "p@ss" not in str(browser.audit())
    scrolled = browser.scroll("down")
    assert scrolled["status"] == "unchanged"
    assert browser.mutated is False

    browser.close()
    assert browser.get_page_content() == {"url": "", "title": "", "text": ""}
