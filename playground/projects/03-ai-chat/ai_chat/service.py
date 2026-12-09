# 编排一轮对话：取出这个会话的历史，打包进预算，调用模型，再把问答记回去。
# 历史只存在内存里，进程一停就没了；这里演示的是会话怎么串起来，不是持久化存储。
# 同一个会话的请求用锁排好队，避免两次回复同时改历史，把顺序写乱。
# 模型返回的内容先检查再入库，空回复或角色不对时不会污染后续上下文。
"""Chat orchestration and in-memory session history."""

import asyncio
import logging
import time
from uuid import uuid4

from ai_chat.context import ContextPacker, ContextSources
from ai_chat.llm import LLMClient
from ai_chat.types import ChatMessage

LOGGER = logging.getLogger(__name__)


# 持有模型、打包器和每个会话的历史。它不关心 HTTP，路由层只调用 complete。
class ChatService:
    """Coordinate history, packing and the LLM adapter."""

    # 会话和锁都按 session_id 分开。锁是为了并发，不是为了把历史存到磁盘。
    def __init__(
        self,
        *,
        llm: LLMClient,
        packer: ContextPacker,
        system_prompt: str,
        max_history_messages: int,
    ) -> None:
        self._llm = llm
        self._packer = packer
        self._system_prompt = system_prompt
        self._max_history_messages = max_history_messages
        self._sessions: dict[str, list[ChatMessage]] = {}
        self._locks: dict[str, asyncio.Lock] = {}

    # 对外只暴露模型名字，调用方不需要拿到真正的客户端对象。
    @property
    def model(self) -> str:
        """Expose the active model name."""

        return self._llm.model

    # 完成一轮对话，返回会话编号和回复正文。没传会话编号时新开一个。
    # 用户消息和助手回复在同一把锁里追加，中途失败就不会只留下半轮历史。
    async def complete(self, session_id: str | None, message: str) -> tuple[str, str]:
        """Run one turn and atomically append user/assistant history."""

        resolved_id = session_id or uuid4().hex
        # setdefault 这段没有 await，别的协程插不进来，所以不会为同一会话创建两把锁。
        lock = self._locks.setdefault(resolved_id, asyncio.Lock())
        started = time.perf_counter()

        async with lock:
            history = self._sessions.setdefault(resolved_id, [])
            user_message: ChatMessage = {"role": "user", "content": message}
            # 当前这句话放进 history 再打包，模型才能看到“这一轮”而不只是旧对话。
            prompt = self._packer.pack(
                ContextSources(
                    system=[{"role": "system", "content": self._system_prompt}],
                    hard_constraints=[],
                    history=[*history, user_message],
                    memory=[],
                    rag=[],
                    tool_results=[],
                )
            )
            assistant = await self._llm.complete(prompt)
            # 角色或正文不合格就不要写入历史，否则下一轮会把坏消息继续交给模型。
            if assistant.get("role") != "assistant" or not assistant.get("content"):
                raise ValueError("LLM must return a non-empty assistant message")

            history.extend((user_message, assistant))
            # 只保留末尾若干条。长度还没超限时切片起点是 0，del history[:0] 不会删任何东西。
            del history[: max(0, len(history) - self._max_history_messages)]

        latency_ms = round((time.perf_counter() - started) * 1000, 2)
        LOGGER.info(
            "chat_completed session_id=%s model=%s latency_ms=%s",
            resolved_id,
            self.model,
            latency_ms,
        )
        return resolved_id, assistant["content"]

    # 返回副本，诊断和测试可以随便读，但改这个列表不会改到服务内部的历史。
    def history(self, session_id: str) -> list[ChatMessage]:
        """Return a defensive history copy for diagnostics and tests."""

        return list(self._sessions.get(session_id, []))
