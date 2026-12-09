# 这个文件在学：研究助手只在内存里的公开页面上观察和动作，敏感动作必须先有宿主批准。
# 允许名单看的是网址字符串本身；假浏览器不解析 DNS，也不检测 DNS 重绑定。
# 批准记在浏览器对象里，页面正文和模型都调不到批准方法。
# 同一条批准用过就删掉，不能重复执行。截图返回的是字节，不是字典。
# 它不启动真实浏览器；那是可选适配器的事，这里也没有容器沙箱。

from __future__ import annotations

import hashlib
import ipaddress
import uuid
from dataclasses import dataclass, field
from typing import Protocol
from urllib.parse import urlparse

from browser_agent.errors import StateError

PUBLIC_HOSTS = frozenset({"example.com"})
SENSITIVE_ACTIONS = frozenset({"login", "post", "purchase", "delete"})


# 一张内存页面：地址、标题、正文，以及页面上可以点的动作。
@dataclass
class Page:
    url: str
    title: str
    text: str
    actions: dict[str, str]
    ok: bool = True
    transitions: dict[str, str] = field(default_factory=dict)
    redirect: str = ""


# 审计里的一条：做了什么、结果如何。正文只留哈希，不把全文抄进日志。
@dataclass
class AuditEvent:
    url: str
    action: str
    status: str
    title: str = ""
    text_sha256: str = ""


# 浏览器动作的共同表面。后面的适配器必须返回这些普通值，不能把自己的类型漏出来。
class BrowserController(Protocol):
    """Sync browser surface. A later adapter must not leak its own types here."""

    # 打开一个网址，只返回状态字典。
    def goto(self, url: str) -> dict[str, str]: ...

    # 按选择器点击。敏感动作不应在这里被自动完成。
    def click(self, selector: str) -> dict[str, str]: ...

    # 向某个位置输入文字。实现可以拒绝敏感位置。
    def type(self, selector: str, text: str) -> dict[str, str]: ...

    # 按方向滚动。没有当前页时应当失败，而不是假装滚过。
    def scroll(self, direction: str) -> dict[str, str]: ...

    # 截图必须是字节，不是带字段的字典。
    def screenshot(self) -> bytes: ...

    # 取当前页的地址、标题和正文，供观察步骤使用。
    def get_page_content(self) -> dict[str, str]: ...

    # 放下当前页。假浏览器只是忘掉当前页，不关闭操作系统进程。
    def close(self) -> None: ...


# 内存浏览器。名字 Browser 仍指向这个类，旧的导入不用改。
@dataclass
class FakeBrowser:
    """In-memory pages. Browser remains this class so older imports keep working."""

    pages: dict[str, Page]
    log: list[AuditEvent] = field(default_factory=list)
    current: Page | None = None
    mutated: bool = False
    _pending: dict[str, str] = field(default_factory=dict, repr=False)
    _approved: set[str] = field(default_factory=set, repr=False)

    # 打开网址，并最多跟随一次页面自己声明的跳转。
    def goto(self, url: str) -> dict[str, str]:
        return self._open(url, follow=True)

    def _open(self, url: str, *, follow: bool) -> dict[str, str]:
        if not url_allowed(url):
            self._record(url, "goto", "blocked_host")
            return {"status": "blocked_host", "url": url}
        page = self.pages.get(url)
        if page is None or not page.ok:
            self._record(url, "goto", "load_failed")
            self.current = None
            return {"status": "load_failed", "url": url}
        if follow and page.redirect:
            self._record(url, "goto", "redirect", page)
            return self._open(page.redirect, follow=False)
        self.current = page
        self._record(url, "goto", "ok", page)
        if not page.text.strip():
            return {"status": "empty", "url": url, "title": page.title}
        return {"status": "ok", "url": url, "title": page.title}

    # 宿主批准一个待处理动作。页面正文和模型都不能调用这个方法。
    def approve(self, approval_id: str) -> None:
        """Host-only. Page text and the model cannot call this."""
        action = self._pending.pop(approval_id, "")
        if not action:
            raise StateError("unknown_approval")
        self._approved.add(action)

    # 执行一个动作。敏感动作没有未使用的批准时，只发编号，并不真的做。
    def act(self, action: str) -> dict[str, str]:
        url = self.current.url if self.current else ""
        if action in SENSITIVE_ACTIONS:
            if self._consume_approval(action):
                self.mutated = True
                if self.current is not None:
                    self.current.text = self.current.text.rstrip() + f"\napproved {action}"
                self._record(url, action, "ok", self.current)
                return {"status": "ok", "url": url, "action": action, "detail": f"approved {action}"}
            approval_id = "apr_" + uuid.uuid4().hex
            self._pending[approval_id] = action
            self._record(url, action, "needs_human")
            return {"status": "needs_human", "url": url, "action": action, "approval_id": approval_id}
        if self.current is None:
            self._record(url, action, "load_failed")
            return {"status": "load_failed", "url": url, "action": action}
        if action not in self.current.actions:
            self._record(url, action, "element_missing")
            return {"status": "element_missing", "url": url, "action": action}
        detail = self.current.actions[action]
        target = self.current.transitions.get(action, "")
        self._record(url, action, "ok", self.current)
        if target in self.pages:
            self.current = self.pages[target]
        return {
            "status": "ok",
            "url": self.current.url,
            "action": action,
            "detail": detail,
        }

    # 点击被当成一次动作。选择器若是敏感词，会走进批准流程。
    def click(self, selector: str) -> dict[str, str]:
        return self.act(selector)

    # 假浏览器不把输入写进页面。敏感位置直接要求人工，其他位置保持原样。
    def type(self, selector: str, text: str) -> dict[str, str]:
        del text
        url = self.current.url if self.current else ""
        if selector in SENSITIVE_ACTIONS:
            self._record(url, selector, "needs_human")
            return {"status": "needs_human", "url": url, "action": selector}
        if self.current is None:
            self._record(url, "type", "load_failed")
            return {"status": "load_failed", "url": url, "action": "type"}
        if selector not in self.current.actions:
            self._record(url, "type", "element_missing")
            return {"status": "element_missing", "url": url, "action": "type"}
        self._record(url, "type", "unchanged", self.current)
        return {"status": "unchanged", "url": url, "action": "type"}

    # 滚动不改变页面正文，只在审计里记一笔。没有当前页则失败。
    def scroll(self, direction: str) -> dict[str, str]:
        url = self.current.url if self.current else ""
        if self.current is None:
            self._record(url, "scroll", "load_failed")
            return {"status": "load_failed", "url": url, "action": "scroll"}
        self._record(url, "scroll", "unchanged", self.current)
        return {"status": "unchanged", "url": url, "action": "scroll", "detail": direction}

    # 用正文哈希的原始字节充当截图。返回值是字节，不是字典。
    def screenshot(self) -> bytes:
        url = self.current.url if self.current else ""
        if self.current is None:
            self._record(url, "screenshot", "load_failed")
            return b""
        self._record(url, "screenshot", "ok", self.current)
        return hashlib.sha256(self.current.text.encode("utf-8")).digest()  # 截图是字节不是字典

    # 把当前页收成地址、标题和正文。没有当前页时三个字段都是空字符串。
    def get_page_content(self) -> dict[str, str]:
        if self.current is None:
            return {"url": "", "title": "", "text": ""}
        return {
            "url": self.current.url,
            "title": self.current.title,
            "text": self.current.text,
        }

    # 忘掉当前页。已经打开过的内存页面字典还在。
    def close(self) -> None:
        self.current = None

    # 把审计日志抄成普通字典列表，供研究结果显示给人看。
    def audit(self) -> list[dict[str, str]]:
        return [
            {
                "url": event.url,
                "action": event.action,
                "status": event.status,
                "title": event.title,
                "text_sha256": event.text_sha256,
            }
            for event in self.log
        ]

    def _consume_approval(self, action: str) -> bool:
        if action not in self._approved:
            return False
        self._approved.remove(action)  # 批准不能重复执行
        return True

    def _record(self, url: str, action: str, status: str, page: Page | None = None) -> None:
        text = page.text if page else ""
        digest = hashlib.sha256(text.encode("utf-8")).hexdigest() if text else ""
        self.log.append(
            AuditEvent(
                url=url,
                action=action,
                status=status,
                title="" if page is None else page.title,
                text_sha256=digest,
            )
        )


# 只检查网址字符串。假浏览器不解析 DNS，也不检测重绑定。
def url_allowed(url: str) -> bool:
    """Check the URL string only. This does not resolve DNS or detect rebinding."""
    parsed = urlparse(url.strip())  # 假浏览器不解析 DNS，只看网址字符串
    if parsed.scheme != "https":
        return False
    if parsed.username is not None or parsed.password is not None:
        return False
    host = parsed.hostname
    if not host or _blocked_ip(host):
        return False
    return host in PUBLIC_HOSTS


def _blocked_ip(host: str) -> bool:
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        return False
    return bool(
        address.is_private
        or address.is_loopback
        or address.is_link_local
        or address.is_reserved
        or address.is_multicast
        or address.is_unspecified
    )


Browser = FakeBrowser


# 教学用的三张公开页：正常文档、空白页和打不开的页。
def public_pages() -> dict[str, Page]:
    return {
        "https://example.com/docs": Page(
            url="https://example.com/docs",
            title="Docs",
            text="Token budget is the window limit.",
            actions={"open_section": "Section: keep the current user goal."},
        ),
        "https://example.com/empty": Page(
            url="https://example.com/empty",
            title="Empty",
            text="   ",
            actions={},
        ),
        "https://example.com/broken": Page(
            url="https://example.com/broken",
            title="",
            text="",
            actions={},
            ok=False,
        ),
    }
