# 在字符预算内挑选要送给模型的消息，预算不够时丢掉次要内容，而不是把请求撑爆。
# 系统提示和硬性约束永远保留；放不下它们就直接报错，不能为了塞历史而丢掉规则。
# 历史优先留最近的几条，记忆、检索结果、工具结果按这个顺序去抢剩下的预算。
# 选中之后再按“规则、补充材料、历史”排好，让模型先看到约束，最后看到用户刚说的话。
"""Priority-aware context packing."""

from dataclasses import dataclass

from ai_chat.types import ChatMessage


# 把不同来源的消息分开，是因为它们的可靠程度和保留优先级不一样，不能混成一个列表再碰运气。
@dataclass(frozen=True, slots=True)
class ContextSources:
    """Inputs grouped by trust and lifecycle."""

    system: list[ChatMessage]
    hard_constraints: list[ChatMessage]
    history: list[ChatMessage]
    memory: list[ChatMessage]
    rag: list[ChatMessage]
    tool_results: list[ChatMessage]


# 按预算打包。字符数只是近似成本，用来在调用模型前主动裁剪，而不是等接口返回超长错误。
class ContextPacker:
    """Pack context under a character budget without dropping hard constraints.

    Priority is system/hard constraints, recent history, memory, RAG, then tool
    results. Lower-priority groups are admitted only after higher-priority ones.
    Within history, newest messages win while final output remains chronological.
    """

    # 预算和历史条数都必须是正数，否则后面的裁剪要么永远失败，要么没有意义。
    def __init__(self, *, budget_chars: int, max_history_messages: int) -> None:
        if budget_chars <= 0 or max_history_messages <= 0:
            raise ValueError("budgets must be positive")
        self._budget_chars = budget_chars
        self._max_history_messages = max_history_messages

    # 返回最终要发给模型的消息。历史在准入时优先，但拼装时放在最后，让最新问题离回复最近。
    def pack(self, sources: ContextSources) -> list[ChatMessage]:
        """Return packed messages in semantic order."""

        required = [*sources.system, *sources.hard_constraints]
        required_cost = self._cost(required)
        # 规则本身已经超预算时，静默删掉规则比失败更危险，所以这里直接拒绝打包。
        if required_cost > self._budget_chars:
            raise ValueError("system and hard constraints exceed context budget")

        remaining = self._budget_chars - required_cost
        # 只在最近的若干条里挑，更老的历史先被条数上限切掉，再按字符预算从新到旧取。
        history = self._take_recent(
            sources.history[-self._max_history_messages :],
            remaining,
        )
        remaining -= self._cost(history)

        optional: list[ChatMessage] = []
        # 记忆、检索、工具结果依次使用剩余预算；前面的组用掉多少，后面的组就少拿多少。
        for group in (sources.memory, sources.rag, sources.tool_results):
            admitted = self._take_prefix(group, remaining)
            optional.extend(admitted)
            remaining -= self._cost(admitted)

        return [*required, *optional, *history]

    # 额外加 8，是给角色分隔和换行留的粗略开销，避免预算只按正文字数估算而偏小。
    @staticmethod
    def _message_cost(message: ChatMessage) -> int:
        return len(message["role"]) + len(message["content"]) + 8

    def _cost(self, messages: list[ChatMessage]) -> int:
        return sum(self._message_cost(message) for message in messages)

    # 从最新的一条往回取，凑满就停。这样留下的是连续的最近对话，而不是东一条西一条的短消息。
    # 取完再反转，输出仍然是从旧到新，模型读到的时间顺序才是对的。
    def _take_recent(
        self,
        messages: list[ChatMessage],
        budget: int,
    ) -> list[ChatMessage]:
        selected: list[ChatMessage] = []
        used = 0
        for message in reversed(messages):
            cost = self._message_cost(message)
            if used + cost > budget:
                break
            selected.append(message)
            used += cost
        selected.reverse()
        return selected

    # 从列表开头往下收，调用方应把更重要的条目放在前面。第一条就放不下时，整组都不再往下看。
    def _take_prefix(
        self,
        messages: list[ChatMessage],
        budget: int,
    ) -> list[ChatMessage]:
        selected: list[ChatMessage] = []
        used = 0
        for message in messages:
            cost = self._message_cost(message)
            if used + cost > budget:
                break
            selected.append(message)
            used += cost
        return selected
