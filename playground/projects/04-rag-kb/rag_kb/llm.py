# 假的回答模型：不联网，只根据提示词里第一条知识库摘录生成一句固定格式的话。
# 它用来把“检索到的资料”走完整个回答流程，让测试不依赖真实模型的发挥。
# 提示词里的资料由流水线拼成以 "- " 开头的行，所以这里专门找这种行。
# 找不到摘录时给一句明确的兜底，而不是返回空白，调用方仍能拿到一条助手消息。
"""Canonical FakeLLM adapter returning an assistant message dictionary."""

from collections.abc import Mapping, Sequence

from rag_kb.types import AssistantMessage


# model 是固定名字，评估和健康检查可以据此确认用的不是外部服务。
class FakeLLM:
    model = "fake-rag-v1"

    # tools 和 kwargs 保留是为了和对话项目的模型接口形状一致，这个假模型不用它们。
    async def complete(
        self,
        messages: Sequence[Mapping[str, str]],
        tools: Sequence[Mapping[str, object]] | None = None,
        **kwargs: object,
    ) -> AssistantMessage:
        del tools, kwargs
        # 从后往前找系统消息：流水线把检索摘录放在最后一条系统提示里。
        context = next(
            (
                message["content"]
                for message in reversed(messages)
                if message.get("role") == "system"
            ),
            "",
        )
        # 摘录以 "- " 开头。没有这种行，就说明上下文里没有可用资料。
        first_line = next(
            (line.removeprefix("- ").strip() for line in context.splitlines() if line.startswith("- ")),
            "未找到可用资料。",
        )
        return {
            "role": "assistant",
            "content": f"根据知识库：{first_line}",
        }
