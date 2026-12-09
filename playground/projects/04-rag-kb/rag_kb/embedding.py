# 把文本变成固定长度的向量，供后面用“方向是否接近”来检索，而不是用关键词硬匹配。
# 这不是神经网络，而是把词哈希到各个维度上，所以没有额外依赖，结果也可以复现。
# 不能用 Python 内置的 hash：它每次启动进程都可能变，同一句话会得到不同向量。
# 向量最后会归一化，这样点积就等于余弦相似度，长短文本不会只因为词多而得分更高。
"""Deterministic local embedding suitable for tests and examples."""

import hashlib
import math
import re
from collections.abc import Sequence

# 英文和数字按词切；中文没有空格，所以按单个汉字先切出来，后面再组成双字。
_TOKEN_PATTERN = re.compile(r"[a-z0-9_]+|[\u4e00-\u9fff]", re.IGNORECASE)


# 维度默认 256。太小会让不同的词经常撞进同一格，检索就会把不相关的文本算成相似。
class FakeEmbedding:
    """Feature-hashing embedding backed by stable BLAKE2 digests.

    Python's built-in ``hash`` is intentionally randomized between processes,
    so it must not be used for reproducible embeddings.
    """

    # 维度至少 8，否则不同的词几乎都会挤进同一格，相似度就失去区分度。
    def __init__(self, dimensions: int = 256) -> None:
        if dimensions < 8:
            raise ValueError("dimensions must be at least 8")
        self.dimensions = dimensions

    # 空文本得到全 0 向量。全 0 不能再除以长度，否则会变成除以零。
    def embed(self, text: str) -> list[float]:
        vector = [0.0] * self.dimensions
        for token in self._tokens(text):
            digest = hashlib.blake2b(token.encode("utf-8"), digest_size=16).digest()
            # 用摘要的前 8 字节选格子，下一位的最低位决定加一还是减一，同一个词每次都一样。
            index = int.from_bytes(digest[:8], "big") % self.dimensions
            sign = 1.0 if digest[8] & 1 else -1.0
            vector[index] += sign
        norm = math.sqrt(sum(value * value for value in vector))
        return vector if norm == 0.0 else [value / norm for value in vector]

    # 批量嵌入只是逐条调用。分开这个方法，是为了索引写入时不必自己写循环。
    def embed_many(self, texts: Sequence[str]) -> list[list[float]]:
        return [self.embed(text) for text in texts]

    # 英文词保留原样；相邻汉字再拼成双字，单字太容易和别的词撞车。
    @staticmethod
    def _tokens(text: str) -> list[str]:
        normalized = text.casefold()
        base = _TOKEN_PATTERN.findall(normalized)
        chinese = [token for token in base if "\u4e00" <= token <= "\u9fff"]
        bigrams = [
            chinese[index] + chinese[index + 1]
            for index in range(len(chinese) - 1)
        ]
        return base + bigrams
