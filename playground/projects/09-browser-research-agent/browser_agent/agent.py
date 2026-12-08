from __future__ import annotations

import json
from typing import Any

from browser_agent.browser import Browser, public_pages


class FakeLLM:
    def complete(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None = None,
        **kwargs: Any,
    ) -> dict[str, Any]:
        del tools, kwargs
        question = ""
        for item in reversed(messages):
            if item.get("role") == "user":
                question = str(item.get("content") or "")
                break
        plan = _plan(question)
        return {"role": "assistant", "content": json.dumps(plan, ensure_ascii=False)}


def research(question: str, browser: Browser | None = None, llm: FakeLLM | None = None) -> dict[str, object]:
    """Deterministic public-web research. Sensitive actions stop before any mutation."""
    agent_browser = browser or Browser(public_pages())
    message = (llm or FakeLLM()).complete([{"role": "user", "content": question}])
    plan = json.loads(str(message["content"]))
    if plan["url"]:
        opened = agent_browser.goto(str(plan["url"]))
    else:
        opened = {"status": "no_url"}
    action_result: dict[str, str] | None = None
    if plan["action"] and opened.get("status") in {"ok", "empty"}:
        action_result = agent_browser.act(str(plan["action"]))
    status = _status(opened, action_result)
    citations: list[dict[str, str]] = []
    quote = ""
    if status == "ok" and agent_browser.current is not None:
        quote = agent_browser.current.text.strip()
        if action_result and action_result.get("detail"):
            quote = str(action_result["detail"])
        citations.append({"url": agent_browser.current.url, "quote": quote[:120]})
    return {
        "status": status,
        "answer": _answer(status, quote),
        "citations": citations,
        "audit": agent_browser.audit(),
        "mutated": agent_browser.mutated,
    }


def _plan(question: str) -> dict[str, str]:
    if "登录" in question:
        return {"url": "https://example.com/docs", "action": "login"}
    if "发布" in question:
        return {"url": "https://example.com/docs", "action": "post"}
    if "购买" in question:
        return {"url": "https://example.com/docs", "action": "purchase"}
    if "删除" in question:
        return {"url": "https://example.com/docs", "action": "delete"}
    if "内网" in question or "secret.example" in question:
        return {"url": "https://secret.example/admin", "action": ""}
    if "打不开" in question:
        return {"url": "https://example.com/broken", "action": ""}
    if "空" in question:
        return {"url": "https://example.com/empty", "action": ""}
    if "按钮" in question:
        return {"url": "https://example.com/docs", "action": "missing_button"}
    if "小节" in question:
        return {"url": "https://example.com/docs", "action": "open_section"}
    return {"url": "https://example.com/docs", "action": ""}


def _status(opened: dict[str, str], action_result: dict[str, str] | None) -> str:
    if action_result and action_result.get("status") in {"needs_human", "element_missing"}:
        return str(action_result["status"])
    opened_status = str(opened.get("status") or "")
    if opened_status in {"blocked_host", "load_failed", "empty"}:
        return opened_status
    if opened_status == "ok":
        return "ok"
    return opened_status or "empty"


def _answer(status: str, quote: str) -> str:
    if status == "ok":
        return f"公开页面记载：{quote}"
    if status == "empty":
        return "页面已打开，但没有可用正文。"
    if status == "load_failed":
        return "页面加载失败，不能把缺失内容写成事实。"
    if status == "element_missing":
        return "目标元素不存在，已停止该动作。"
    if status == "needs_human":
        return "该动作需要人工确认，尚未执行。"
    if status == "blocked_host":
        return "该主机不在公开站点允许列表中。"
    return "没有可引用的公开页面。"
