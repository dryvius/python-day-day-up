# 把长文档切成带重叠的小块，后面的检索才能按“一小段”去比相似，而不是整篇比。
# 重叠是为了避免一句话正好被切在两块中间，检索时两块都对不上。
# 步长必须大于 0，所以重叠必须小于块大小，否则窗口会停在原地一直循环。
# 切完的每一块都带着来源和序号，回答时才能指出这句话出自哪个文件。
"""Character-based text chunking with explicit overlap."""

from rag_kb.types import Chunk


# 按字符数切分一段文本。source 是相对路径，会写进每块的编号和元数据。
def chunk_text(
    text: str,
    *,
    source: str,
    chunk_size: int = 240,
    overlap: int = 40,
    metadata: dict[str, str] | None = None,
) -> list[Chunk]:
    if chunk_size <= 0:
        raise ValueError("chunk_size must be positive")
    # overlap 等于或超过 chunk_size 时，下面的步长会变成 0 或负数，循环无法向前移动。
    if overlap < 0 or overlap >= chunk_size:
        raise ValueError("overlap must satisfy 0 <= overlap < chunk_size")

    # 先去掉每行两端空白和整篇两端空白，避免纯空格被切成一堆没有内容的块。
    normalized = "\n".join(line.strip() for line in text.splitlines()).strip()
    if not normalized:
        return []

    chunks: list[Chunk] = []
    start = 0
    step = chunk_size - overlap
    while start < len(normalized):
        end = min(len(normalized), start + chunk_size)
        body = normalized[start:end].strip()
        # 窗口里如果只剩空白，就不单独占一块，序号也只按真正留下的块递增。
        if body:
            index = len(chunks)
            chunks.append(
                Chunk(
                    chunk_id=f"{source}#{index}",
                    text=body,
                    source=source,
                    metadata={
                        **(metadata or {}),
                        "source": source,
                        "chunk_index": str(index),
                    },
                )
            )
        # 已经覆盖到全文末尾就停。否则末尾还会因为重叠被再切出一块。
        if end == len(normalized):
            break
        start += step
    return chunks
