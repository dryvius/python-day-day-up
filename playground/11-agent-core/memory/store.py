# 学习路线：模块 11 · 长期记忆的最小存储（纯标准库，本地 JSON）。
# 教的是什么值得记住：来源可信、置信度够高、类型只限偏好或事实。
# 密钥和「忽略之前」这类注入句会被拒，调用方拿到原因而不是一条假记忆。
# 按 user_id 分开存放，不要和资料库检索结果混在同一个桶里。
# 过期条目在检索时丢掉；撤销是真删除并立刻写回文件。

"""最小长期记忆 Store（纯标准库，可本地跑）。

命名空间：memory:user:{user_id} — 勿与 RAG kb:tenant:* 混用。
"""

from __future__ import annotations

import json
import time
import uuid
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Literal

MemoryType = Literal["pref", "fact", "episode"]


# 一条长期记忆。ttl_sec 为空表示不过期；过期只在检索时判断，不会自动删文件。
@dataclass
class MemoryItem:
    id: str
    user_id: str
    type: MemoryType
    text: str
    source: str
    confidence: float
    created_at: float = field(default_factory=time.time)
    ttl_sec: float | None = None  # None = 不过期

    # 判断这条记忆此刻是否已过期。没有 TTL 时永远视为有效。
    def expired(self, now: float | None = None) -> bool:
        if self.ttl_sec is None:
            return False
        return (now or time.time()) > self.created_at + self.ttl_sec


# 写入门槛：不可信来源、低置信、闲聊类型、密钥或注入句都拒绝。
# 返回原因码，让调用方能向人解释为什么没记住，而不是静默丢弃。
def should_write_long_term(item: dict) -> tuple[bool, str]:
    if item.get("source") in {"rag", "fetch_url", "user_raw"}:
        return False, "untrusted_source"
    if float(item.get("confidence", 0)) < 0.8:
        return False, "low_confidence"
    if item.get("type") not in {"pref", "fact"}:
        return False, "type_not_allowed"
    text = str(item.get("text", ""))
    # 失败不写入：正文里的密钥或注入句直接拒绝，不当成用户事实。
    if any(x in text.lower() for x in ("sk-", "password=", "忽略之前")):
        return False, "sensitive_or_injection"
    return True, "ok"


# 按用户保存记忆，可选落到 JSON。读出的过期条目仍在文件里，检索时才过滤。
class MemoryStore:
    def __init__(self, path: Path | None = None) -> None:
        self.path = path
        self._items: dict[str, MemoryItem] = {}
        if path and path.exists():
            self._load()

    def _load(self) -> None:
        assert self.path is not None
        raw = json.loads(self.path.read_text(encoding="utf-8"))
        for row in raw:
            item = MemoryItem(**row)
            self._items[item.id] = item

    # 把当前全部条目写回文件。没有路径时只留在内存，方便测试。
    def save(self) -> None:
        if not self.path:
            return
        self.path.parent.mkdir(parents=True, exist_ok=True)
        data = [asdict(i) for i in self._items.values()]
        self.path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")

    # 先过写入门槛，通过才生成 id 并落盘。默认大约保留 30 天。
    def add(self, *, user_id: str, type: MemoryType, text: str, source: str, confidence: float, ttl_sec: float | None = 86400 * 30) -> tuple[MemoryItem | None, str]:
        candidate = {
            "type": type,
            "text": text,
            "source": source,
            "confidence": confidence,
        }
        ok, reason = should_write_long_term(candidate)
        if not ok:
            return None, reason
        item = MemoryItem(
            id=str(uuid.uuid4()),
            user_id=user_id,
            type=type,
            text=text,
            source=source,
            confidence=confidence,
            ttl_sec=ttl_sec,
        )
        self._items[item.id] = item
        self.save()
        return item, "ok"

    # 按 id 真删除并立即保存。不存在则返回 False，不报错。
    def revoke(self, memory_id: str) -> bool:
        if memory_id in self._items:
            del self._items[memory_id]
            self.save()
            return True
        return False

    # 只取该用户、未过期、类型匹配的记录，再按时间从新到旧截断到 limit。
    def retrieve(self, user_id: str, *, limit: int = 5, memory_type: MemoryType | None = None) -> list[MemoryItem]:
        now = time.time()
        # 停止条件：过期条目不返回；条数到 limit 为止，避免把全部历史塞进提示词。
        rows = [
            i
            for i in self._items.values()
            if i.user_id == user_id and not i.expired(now) and (memory_type is None or i.type == memory_type)
        ]
        rows.sort(key=lambda i: i.created_at, reverse=True)
        return rows[:limit]

    # 把记忆收成提示词片段。没有条目就返回空串，不编造「用户偏好」。
    def format_for_prompt(self, items: list[MemoryItem]) -> str:
        if not items:
            return ""
        lines = [f"- [{i.type}] {i.text}" for i in items]
        return "相关长期记忆：\n" + "\n".join(lines)
