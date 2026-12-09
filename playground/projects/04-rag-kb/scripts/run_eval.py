# 用固定的问答样本给知识库打分，并分成“检索是否命中”和“该拒答时是否拒答”两项。
# 两项分开算，是因为一个总是拒答的系统不该在检索分数上看起来很好，反过来也一样。
# 样本文件是 JSON，预期来源和“是否应该拒答”由数据决定，不写死在这段代码里。
# 只要有任何一项没全对，进程就以非 0 退出，方便放进自动检查里当失败处理。
"""Run retrieval Hit@K and refusal evaluation as separate metrics."""

import argparse
import asyncio
import json
from pathlib import Path
from typing import TypedDict, cast

from rag_kb.pipeline import RAGPipeline

# 本文件在 scripts/ 下，parents[1] 才是项目根，样本文档和默认题目都相对这个根目录。
PROJECT_ROOT = Path(__file__).resolve().parents[1]


# 一条考题。expected_source 为空通常配合 expect_refusal：这种题不该在资料里找到答案。
class EvalCase(TypedDict):
    id: str
    question: str
    expected_source: str | None
    expect_refusal: bool


# 返回四个数：检索答对几条、检索共几条、拒答答对几条、拒答共几条。
# 拒答题不计入检索分母，否则“正确地拒绝”会被当成“没检索到预期文件”。
async def evaluate(cases_path: Path) -> tuple[int, int, int, int]:
    cases = cast(
        list[EvalCase],
        json.loads(cases_path.read_text(encoding="utf-8")),
    )
    pipeline = RAGPipeline()
    pipeline.ingest(PROJECT_ROOT / "data" / "sample_docs")

    hit_passed = hit_total = refusal_passed = refusal_total = 0
    for case in cases:
        answer = await pipeline.ask(case["question"])
        if case["expect_refusal"]:
            refusal_total += 1
            # bool 变成 1 或 0，用来累加答对的次数，而不必再写 if。
            refusal_passed += int(answer["refused"])
            continue
        hit_total += 1
        # 命中看引用里有没有预期文件，不要求它排在第一名。
        sources = {citation["source"] for citation in answer["citations"]}
        hit_passed += int(case["expected_source"] in sources)

    return hit_passed, hit_total, refusal_passed, refusal_total


# 命令行入口。默认读项目里的 eval/cases.json，也可以用 --cases 换一套题目。
def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--cases",
        type=Path,
        default=PROJECT_ROOT / "eval" / "cases.json",
    )
    args = parser.parse_args()
    hit_passed, hit_total, refusal_passed, refusal_total = asyncio.run(
        evaluate(args.cases)
    )
    print(f"Retrieval Hit@K: {hit_passed}/{hit_total}")
    print(f"Refusal accuracy: {refusal_passed}/{refusal_total}")
    # 两项都全对才返回 0。任何一项有遗漏，表达式为 True，转成退出码 1。
    return int(hit_passed != hit_total or refusal_passed != refusal_total)


# 直接运行脚本时，把 main 的退出码交给解释器，而不是把数字当成普通返回值丢掉。
if __name__ == "__main__":
    raise SystemExit(main())
