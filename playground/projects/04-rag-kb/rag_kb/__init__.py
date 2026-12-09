# rag_kb 是一个不依赖外部模型服务的检索增强示例：先查资料，再据资料回答。
# 公开入口只有 RAGPipeline。切块、向量、索引和假模型都是它内部使用的零件。
# “确定性”指同一批文档和同一个问题，重复运行会得到同样的检索结果。
# __all__ 只导出流水线，避免调用方依赖还可能调整的内部类。
"""Deterministic, dependency-free RAG reference implementation."""

from rag_kb.pipeline import RAGPipeline

__all__ = ["RAGPipeline"]
