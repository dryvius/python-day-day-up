# 把“读文档、切块、检索、生成回答”串成一条流水线，调用方只要 ingest 然后 ask。
# 检索分数太低就拒绝回答，不把不相干的片段交给模型编造。
# 回答里带引用：来源路径、块编号、摘录和分数，方便核对这句话是不是真的来自资料。
# 导入时按文件名排序并使用相对路径，同一批文档重复运行，引用路径不会变来变去。
"""End-to-end document ingestion and grounded question answering."""

from pathlib import Path

from rag_kb.chunking import chunk_text
from rag_kb.embedding import FakeEmbedding
from rag_kb.index import InMemoryIndex
from rag_kb.llm import FakeLLM
from rag_kb.types import Answer, Citation, SearchResult

REFUSAL = "知识库中没有足够资料回答该问题。"


# 默认块大小、重叠、取几条、最低分数都集中在构造函数里，评估脚本不用自己再配一套。
class RAGPipeline:
    # 这些数决定切多细、取几条、多相似才算命中。集中在这里，评估脚本不用再配一套。
    def __init__(
        self,
        *,
        chunk_size: int = 240,
        overlap: int = 40,
        top_k: int = 3,
        min_score: float = 0.15,
    ) -> None:
        self.chunk_size = chunk_size
        self.overlap = overlap
        self.top_k = top_k
        # 低于这个分数的命中当作“没检索到”。阈值是为了拦住弱相关片段，而不是为了多返回几条。
        self.min_score = min_score
        self.index = InMemoryIndex(FakeEmbedding())
        self.llm = FakeLLM()

    # 读取目录里的 md 和 txt，切块后写入索引，返回切出来的块数。
    def ingest(self, directory: Path) -> int:
        # 先清空，重复导入同一个目录时不会把上一轮的块再留一份。
        self.index.clear()
        chunks = []
        # sorted 让遍历顺序稳定；Windows 和 Linux 的目录顺序本身并不保证相同。
        for path in sorted(directory.rglob("*")):
            if not path.is_file() or path.suffix.lower() not in {".md", ".txt"}:
                continue
            # as_posix 把路径写成 a/b.md，避免引用里出现 Windows 的反斜杠。
            source = path.relative_to(directory).as_posix()
            chunks.extend(
                chunk_text(
                    path.read_text(encoding="utf-8"),
                    source=source,
                    chunk_size=self.chunk_size,
                    overlap=self.overlap,
                    metadata={"extension": path.suffix.lower()},
                )
            )
        self.index.add(chunks)
        return len(chunks)

    # 先按相似度取 top_k，再丢掉达不到最低分数的结果。全部被丢掉就表示资料不够。
    def retrieve(self, question: str) -> list[SearchResult]:
        return [
            result
            for result in self.index.search(question, top_k=self.top_k)
            if result.score >= self.min_score
        ]

    # 有检索结果才调用模型；没有结果时直接拒绝，refused 让评估能单独统计“该拒答时有没有拒”。
    async def ask(self, question: str) -> Answer:
        results = self.retrieve(question)
        if not results:
            return {"answer": REFUSAL, "citations": [], "refused": True}

        citations: list[Citation] = [
            {
                "source": result.chunk.source,
                "chunk_id": result.chunk.chunk_id,
                "snippet": result.chunk.text[:160],
                "score": round(result.score, 6),
            }
            for result in results
        ]
        # 只把摘录放进系统提示，并要求模型只依据这些片段回答，减少脱离资料发挥。
        context = "\n".join(
            f"- [{citation['source']}] {citation['snippet']}" for citation in citations
        )
        assistant = await self.llm.complete(
            [
                {
                    "role": "system",
                    "content": "仅依据以下知识库片段回答：\n" + context,
                },
                {"role": "user", "content": question},
            ]
        )
        return {
            "answer": assistant["content"],
            "citations": citations,
            "refused": False,
        }
