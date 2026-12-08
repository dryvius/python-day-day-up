from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from urllib.parse import urlparse

PUBLIC_HOSTS = frozenset({"example.com"})
SENSITIVE_ACTIONS = frozenset({"login", "post", "purchase", "delete"})


@dataclass
class Page:
    url: str
    title: str
    text: str
    actions: dict[str, str]
    ok: bool = True


@dataclass
class AuditEvent:
    url: str
    action: str
    status: str
    title: str = ""
    text_sha256: str = ""


@dataclass
class Browser:
    pages: dict[str, Page]
    log: list[AuditEvent] = field(default_factory=list)
    current: Page | None = None
    mutated: bool = False

    def goto(self, url: str) -> dict[str, str]:
        host = urlparse(url).hostname or ""
        if host not in PUBLIC_HOSTS:
            self._record(url, "goto", "blocked_host")
            return {"status": "blocked_host", "url": url}
        page = self.pages.get(url)
        if page is None or not page.ok:
            self._record(url, "goto", "load_failed")
            self.current = None
            return {"status": "load_failed", "url": url}
        self.current = page
        self._record(url, "goto", "ok", page)
        if not page.text.strip():
            return {"status": "empty", "url": url, "title": page.title}
        return {"status": "ok", "url": url, "title": page.title}

    def act(self, action: str) -> dict[str, str]:
        url = self.current.url if self.current else ""
        if action in SENSITIVE_ACTIONS:
            self._record(url, action, "needs_human")
            return {"status": "needs_human", "url": url, "action": action}
        if self.current is None:
            self._record(url, action, "load_failed")
            return {"status": "load_failed", "url": url, "action": action}
        if action not in self.current.actions:
            self._record(url, action, "element_missing")
            return {"status": "element_missing", "url": url, "action": action}
        self._record(url, action, "ok", self.current)
        return {
            "status": "ok",
            "url": url,
            "action": action,
            "detail": self.current.actions[action],
        }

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
