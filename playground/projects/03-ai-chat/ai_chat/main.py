# 聊天服务的 HTTP 入口：普通 JSON 一次返回，或者用 SSE 把回复切成小段推送。
# create_app 允许从外面注入配置和模型，测试不必改环境变量，也不必真的访问网络。
# 流式接口先等完整回复，再按固定字数切片；它演示的是 SSE 写法，不是模型逐 token 输出。
# 客户端中途断开时取消还没完成的任务，避免没人听了还继续占用模型调用。
"""FastAPI application and JSON/SSE chat endpoints."""

import asyncio
from collections.abc import AsyncIterator

from fastapi import FastAPI, Request
from fastapi.responses import StreamingResponse

from ai_chat.config import Settings, get_settings
from ai_chat.context import ContextPacker
from ai_chat.llm import FakeLLM, LLMClient, OpenAICompatibleLLM
from ai_chat.logging_setup import configure_logging
from ai_chat.schemas import ChatRequest, ChatResponse
from ai_chat.service import ChatService
from ai_chat.streaming import sse_event, sse_heartbeat


# 按配置选模型并创建应用。已经传入 llm 时不再看 llm_mode，方便测试替换实现。
def create_app(
    *,
    settings: Settings | None = None,
    llm: LLMClient | None = None,
) -> FastAPI:
    """Build an application with explicit injectable dependencies."""

    resolved_settings = settings or get_settings()
    resolved_llm = llm
    if resolved_llm is None and resolved_settings.llm_mode == "fake":
        resolved_llm = FakeLLM(resolved_settings.model_name)
    elif resolved_llm is None and resolved_settings.llm_mode == "openai-compatible":
        # 真实模式没有密钥就无法调用，提前失败比发一个必然 401 的请求更清楚。
        if resolved_settings.llm_api_key is None:
            raise ValueError("LLM_API_KEY is required for openai-compatible mode")
        resolved_llm = OpenAICompatibleLLM(
            base_url=resolved_settings.llm_base_url,
            api_key=resolved_settings.llm_api_key.get_secret_value(),
            model=resolved_settings.model_name,
            timeout_seconds=resolved_settings.llm_timeout_seconds,
            max_retries=resolved_settings.llm_max_retries,
        )
    elif resolved_llm is None:
        raise ValueError(f"unsupported LLM_MODE: {resolved_settings.llm_mode}")

    configure_logging()
    application = FastAPI(title=resolved_settings.app_name, version="1.0.0")
    service = ChatService(
        llm=resolved_llm,
        packer=ContextPacker(
            budget_chars=resolved_settings.context_budget_chars,
            max_history_messages=resolved_settings.max_history_messages,
        ),
        system_prompt=resolved_settings.system_prompt,
        max_history_messages=resolved_settings.max_history_messages,
    )
    application.state.chat_service = service

    # 健康检查顺便带上当前模型名，用来确认进程起来的是假模型还是真实配置。
    @application.get("/health", tags=["system"])
    async def health() -> dict[str, str]:
        return {"status": "ok", "model": service.model}

    # 非流式：等这一轮完全结束，再一次性返回会话编号和整段回复。
    @application.post("/v1/chat", response_model=ChatResponse, tags=["chat"])
    async def chat(payload: ChatRequest) -> ChatResponse:
        session_id, reply = await service.complete(payload.session_id, payload.message)
        return ChatResponse(session_id=session_id, reply=reply, model=service.model)

    # 流式：等待期间发心跳；回复到齐后按字数切成 delta，最后发 done。
    @application.post("/v1/chat/stream", tags=["chat"])
    async def chat_stream(payload: ChatRequest, request: Request) -> StreamingResponse:
        # 生成器负责真正往连接上写字节。先把 complete 丢到后台任务，才能边等边发心跳。
        async def events() -> AsyncIterator[bytes]:
            completion = asyncio.create_task(
                service.complete(payload.session_id, payload.message)
            )
            try:
                while not completion.done():
                    # 浏览器或调用方已经断开时，取消模型调用，不要继续生成没人接收的回复。
                    if await request.is_disconnected():
                        completion.cancel()
                        return
                    done, _ = await asyncio.wait(
                        {completion},
                        timeout=resolved_settings.heartbeat_seconds,
                    )
                    # wait 超时说明回复还没好，发一条心跳，避免中间代理把空闲连接掐掉。
                    if not done:
                        yield sse_heartbeat()

                session_id, reply = completion.result()
                for index in range(0, len(reply), resolved_settings.stream_chunk_chars):
                    if await request.is_disconnected():
                        return
                    chunk = reply[index : index + resolved_settings.stream_chunk_chars]
                    yield sse_event("delta", {"content": chunk})
                    # 让出一次事件循环，已写出的片段才有机会被真正刷新给客户端。
                    await asyncio.sleep(0)
                yield sse_event(
                    "done",
                    {"session_id": session_id, "model": service.model},
                )
            except asyncio.CancelledError:
                raise
            # SSE 已开始发送后不能改 HTTP 状态；此边界把未知 Provider 故障
            # 转成稳定的 error 事件，且不向客户端泄漏异常或凭证。
            except Exception:
                yield sse_event(
                    "error",
                    {"code": "stream_failed", "message": "stream interrupted"},
                )
            finally:
                # 无论正常结束、断开还是出错，只要任务还挂着就取消，避免后台继续跑。
                if not completion.done():
                    completion.cancel()

        return StreamingResponse(
            events(),
            media_type="text/event-stream",
            headers={
                # 禁止缓存，并告诉反向代理不要把流式响应攒成一整块再转发。
                "Cache-Control": "no-cache",
                "X-Accel-Buffering": "no",
            },
        )

    return application


# 给 uvicorn ai_chat.main:app 使用的默认应用。测试可以不走这个对象，自己调用 create_app。
app = create_app()
