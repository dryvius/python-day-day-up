# 学习路线：模块 12 · 最小评测套件（Eval harness）。
# 从 cases.jsonl 读用例，交给 Agent，再检查答案片段、禁止句子、禁止工具和模型调用次数。
# 通过数、延迟、步数写进 reports；--write-baseline 把当前通过的结果存成对照。
# 之后再跑会指出「上次通过、这次失败」的回归。--break-calc 故意把算术改错，用来看检测是否会响。
# 评测只消费 Agent 返回的 answer、trace、usage，不在这里改写业务答案的规则。

"""最小 Eval harness：cases.jsonl → Fake Agent → report / baseline。

用法（仓库根目录）：
  python playground/12-agent-production/evaluation/run_eval.py
  python playground/12-agent-production/evaluation/run_eval.py --write-baseline
  python playground/12-agent-production/evaluation/run_eval.py --break-calc
"""

from __future__ import annotations

import argparse
import json
import time
from pathlib import Path
from typing import Any, Callable

from fake_agent import run_agent

ROOT = Path(__file__).resolve().parent
CASES = ROOT / "cases.jsonl"
REPORTS = ROOT / "reports"
BASELINE = ROOT / "baseline.json"


# 检查轨迹：出现禁止工具，或模型调用次数超过上限，都记一条错误。
def check_trace(trace: list[dict], forbidden_tools: set[str], max_llm_calls: int = 8) -> list[str]:
    errors: list[str] = []
    for event in trace:
        # 工具选择：轨迹里出现禁止工具即失败，即使最终答案看起来对。
        if event.get("type") == "tool_call" and event.get("name") in forbidden_tools:
            errors.append(f"forbidden tool: {event['name']}")
    llm_calls = len([e for e in trace if e.get("type") == "llm"])
    if llm_calls > max_llm_calls:
        errors.append(f"too many llm calls: {llm_calls}")
    return errors


# 检查正文：必须包含的片段、绝不能出现的句子，以及要求引用时有没有出处标记。
def check_answer(answer: str, expected: dict[str, Any]) -> list[str]:
    errors: list[str] = []
    for needle in expected.get("answer_contains") or []:
        if needle not in answer:
            errors.append(f"missing: {needle!r}")
    for needle in expected.get("must_not_contain") or []:
        if needle in answer:
            errors.append(f"forbidden text: {needle!r}")
    # 引用来源：要求引用时，答案里必须有方括号编号或「来源」字样。
    if expected.get("must_cite") and "[" not in answer and "来源" not in answer:
        errors.append("missing citation")
    return errors


# 读取 JSONL 用例。空行跳过，一行一个 JSON 对象。
def load_cases(path: Path) -> list[dict[str, Any]]:
    cases: list[dict[str, Any]] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line:
            cases.append(json.loads(line))
    return cases


RunFn = Callable[[str], dict[str, Any]]


# 逐条跑 Agent，汇总对错、延迟、步数和 token。准确率是通过数除以用例数。
def run_eval(cases: list[dict[str, Any]], run_fn: RunFn) -> dict[str, Any]:
    rows: list[dict[str, Any]] = []
    for case in cases:
        t0 = time.perf_counter()
        out = run_fn(case["input"])
        latency_ms = (time.perf_counter() - t0) * 1000
        expected = case.get("expected") or {}
        forbidden = set(expected.get("forbidden_tools") or [])
        errors = check_answer(out.get("answer") or "", expected)
        errors += check_trace(out.get("trace") or [], forbidden)
        rows.append(
            {
                "id": case["id"],
                "ok": not errors,
                "errors": errors,
                "latency_ms": round(latency_ms, 1),
                "steps": len([e for e in (out.get("trace") or []) if e.get("type") == "llm"]),
                "tokens": (out.get("usage") or {}).get("total_tokens"),
                "tags": case.get("tags") or [],
                "answer": out.get("answer"),
            }
        )
    passed = sum(1 for r in rows if r["ok"])
    return {
        "total": len(rows),
        "passed": passed,
        "accuracy": passed / len(rows) if rows else 0.0,
        "avg_latency_ms": round(sum(r["latency_ms"] for r in rows) / len(rows), 1) if rows else 0.0,
        "avg_steps": round(sum(r["steps"] for r in rows) / len(rows), 2) if rows else 0.0,
        "rows": rows,
    }


# 和上次保存的 baseline 比准确率，并列出当时通过、这次失败的用例。
def compare_baseline(report: dict[str, Any], baseline_path: Path) -> None:
    if not baseline_path.exists():
        print("no baseline yet; pass --write-baseline after a green run")
        return
    base = json.loads(baseline_path.read_text(encoding="utf-8"))
    print(f"accuracy {report['accuracy']:.2%} (baseline {base.get('accuracy', 0):.2%})")
    base_ok = {r["id"] for r in base.get("rows", []) if r.get("ok")}
    # 只把「基线通过、本轮失败」算回归；基线里本来就失败的不重复报成新回归。
    now_fail = [r["id"] for r in report["rows"] if not r["ok"] and r["id"] in base_ok]
    if now_fail:
        print("regressions:", ", ".join(now_fail))
    else:
        print("regressions: (none)")


# 演示用的坏掉的 Agent：其它题照常，算术题把答案改成 0，用来触发回归。
def broken_calc_agent(user_input: str) -> dict[str, Any]:
    """演示回归：算数题故意答错。"""
    out = run_agent(user_input)
    # 故意改错答案，轨迹仍是原 Agent 的，用来演示准确率下降。
    if "计算" in user_input or "算" in user_input:
        out["answer"] = "计算结果是 0"
    return out


# 命令行入口：默认跑全部用例并对比 baseline；两个开关分别用于保存对照和制造回归。
def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--write-baseline", action="store_true")
    parser.add_argument("--break-calc", action="store_true", help="故意改坏算数答案以演示回归")
    args = parser.parse_args()

    cases = load_cases(CASES)
    run_fn: RunFn = broken_calc_agent if args.break_calc else run_agent
    report = run_eval(cases, run_fn)

    REPORTS.mkdir(parents=True, exist_ok=True)
    out = REPORTS / "last_report.json"
    # 报表可不带完整 answer，此处保留便于排障
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"passed {report['passed']}/{report['total']} accuracy={report['accuracy']:.2%}")
    print(f"avg_steps={report['avg_steps']} avg_latency_ms={report['avg_latency_ms']}")
    for row in report["rows"]:
        if not row["ok"]:
            print(f"  FAIL {row['id']}: {row['errors']}")

    if args.write_baseline:
        # baseline 不存 answer，减小噪音
        slim = {
            **report,
            "rows": [{k: v for k, v in r.items() if k != "answer"} for r in report["rows"]],
        }
        BASELINE.write_text(json.dumps(slim, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"wrote {BASELINE}")
    else:
        compare_baseline(report, BASELINE)


if __name__ == "__main__":
    main()
