# 一个放在内存里的向量索引：写入文本块，再按问题和可选的元数据找出最相近的几块。
# 向量已经归一化，所以点积越大表示方向越接近，也就是越相关。
# 分数相同时按块编号排序，结果不跟着插入顺序或字典顺序偶然变化。
# 这是教学用的小索引，数据全在进程内存里，重启后需要重新 ingest。
"""In-memory cosine index with metadata filtering and deterministic ordering."""

from collections.abc import Mapping, Sequence

from rag_kb.embedding import FakeEmbedding
from rag_kb.types import Chunk, SearchResult


# 同时保存原文块和它的向量。查询时不再重新嵌入全部文档以外的内容，只嵌入这次的问题。
class InMemoryIndex:
    # 嵌入器从外面传入，索引自己不决定向量怎么算，方便以后换成别的实现。
    def __init__(self, embedding: FakeEmbedding) -> None:
        self._embedding = embedding
        self._records: list[tuple[Chunk, list[float]]] = []

    # strict=True：块的数量和向量的数量必须一致，嵌入器少返回一条就立刻失败。
    def add(self, chunks: Sequence[Chunk]) -> None:
        vectors = self._embedding.embed_many([chunk.text for chunk in chunks])
        self._records.extend(zip(chunks, vectors, strict=True))

    # 重新导入文档前先清空，否则旧块会和新块混在一起被检索到。
    def clear(self) -> None:
        self._records.clear()

    # top_k 是最多返回几条。过滤条件是“元数据必须包含这些键值”，不是全文搜索语法。
    def search(
        self,
        query: str,
        *,
        top_k: int = 3,
        metadata_filter: Mapping[str, str] | None = None,
    ) -> list[SearchResult]:
        if top_k <= 0:
            raise ValueError("top_k must be positive")
        query_vector = self._embedding.embed(query)
        scored = [
            SearchResult(chunk=chunk, score=_dot(query_vector, vector))
            for chunk, vector in self._records
            if _matches(chunk, metadata_filter)
        ]
        # 分数高的在前；分数相同则块编号小的在前，测试和重复运行才有稳定顺序。
        scored.sort(key=lambda result: (-result.score, result.chunk.chunk_id))
        return scored[:top_k]

    # 让 len(index) 表示当前有多少块，调用方不用去翻内部列表。
    def __len__(self) -> int:
        return len(self._records)


# 两个等长向量的点积。长度不同说明嵌入过程有 bug，strict=True 会直接报错而不是悄悄截断。
def _dot(left: Sequence[float], right: Sequence[float]) -> float:
    return sum(a * b for a, b in zip(left, right, strict=True))


# 没有过滤条件时全部保留。有条件时，每个要求的键都必须等于期望值，多出来的元数据不影响。
def _matches(chunk: Chunk, expected: Mapping[str, str] | None) -> bool:
    if expected is None:
        return True
    return all(chunk.metadata.get(key) == value for key, value in expected.items())
