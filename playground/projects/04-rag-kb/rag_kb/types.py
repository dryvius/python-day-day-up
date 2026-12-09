# 检索流水线里传来传去的几种数据结构：消息、引用、回答、文本块和检索命中。
# 用 TypedDict 描述字典形状，是因为这些对象最后要放进 JSON 或提示词，不必做成复杂的类。
# Chunk 和 SearchResult 用不可变数据类，放进索引之后不会被别处悄悄改掉正文或分数。
# 这个文件没有检索或生成逻辑，只让各模块对“一条记录里有哪些字段”达成一致。
"""Shared typed records for the RAG pipeline."""

from dataclasses import dataclass
from typing import TypedDict


# 模型返回的一条消息。这里只要求有角色和正文，不限制角色的取值。
class AssistantMessage(TypedDict):
    role: str
    content: str


# 回答时附带的一条出处。snippet 是片段摘录，score 是这次检索的相似度。
class Citation(TypedDict):
    source: str
    chunk_id: str
    snippet: str
    score: float


# refused 为真表示没有足够资料、没有调用模型编答案。citations 此时应为空。
class Answer(TypedDict):
    answer: str
    citations: list[Citation]
    refused: bool


# 切块后的最小单位。chunk_id 在同一个来源文件里按序号区分，metadata 给过滤检索用。
@dataclass(frozen=True, slots=True)
class Chunk:
    chunk_id: str
    text: str
    source: str
    metadata: dict[str, str]


# 一次检索命中的块和分数。分数来自向量点积，越大表示和问题越接近。
@dataclass(frozen=True, slots=True)
class SearchResult:
    chunk: Chunk
    score: float
