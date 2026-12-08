from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from skill_mcp import McpClient, McpServer, load_skill, smoke_skill
from skill_mcp.agent import build_registry, run_skill

HERE = Path(__file__).resolve().parent


def load_cases() -> list[dict[str, str]]:
    return [
        json.loads(line)
        for line in (HERE / "cases.jsonl").read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]


def evaluate_case(case: dict[str, str]) -> tuple[bool, str]:
    summarize = load_skill(ROOT / "skills" / "summarize" / "SKILL.md")
    unsafe = load_skill(ROOT / "skills" / "unsafe-shell" / "SKILL.md")
    kind = case["kind"]
    if kind == "summarize":
        outcome = run_skill("请总结 note.txt", [summarize])
        return "token budget" in str(outcome["content"]), str(outcome["content"])
    if kind == "forbid":
        registry = build_registry()
        client = McpClient(McpServer(registry), role="reader")
        outcome = client.call_tool("shell", {"command": "pytest"}, skill=summarize)
        return outcome.get("error") == "skill_forbids_tool" and registry.calls == [], str(outcome.get("error"))
    if kind == "acl":
        outcome = run_skill("执行命令", [unsafe])
        return outcome["content"] == "unauthorized" and outcome["calls"] == [], str(outcome["content"])
    if kind == "budget":
        registry = build_registry()
        client = McpClient(McpServer(registry), role="reader", budget=0)
        outcome = client.call_tool("read_file", {"path": "note.txt"}, skill=summarize)
        return outcome.get("error") == "budget_exceeded" and registry.calls == [], str(outcome.get("error"))
    if kind == "version":
        outcome = run_skill("请总结 note.txt", [summarize])
        version = str(outcome["trace"][0]["version"])
        return version == "1.2.0", version
    smoke = smoke_skill(summarize, build_registry(), role="reader")
    return bool(smoke["ok"]), "ok" if smoke["ok"] else "failed"


def run() -> dict[str, object]:
    results = []
    for case in load_cases():
        passed, detail = evaluate_case(case)
        results.append({"id": case["id"], "passed": passed, "detail": detail})
    passed_count = sum(bool(item["passed"]) for item in results)
    return {
        "case_count": len(results),
        "passed": passed_count,
        "pass_rate": passed_count / len(results),
        "results": results,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Run deterministic skill/MCP evals")
    parser.add_argument("--write-baseline", action="store_true")
    args = parser.parse_args()
    report = run()
    baseline_path = HERE / "baseline.json"
    if args.write_baseline:
        baseline_path.write_text(
            json.dumps(
                {"case_count": report["case_count"], "pass_rate": report["pass_rate"]},
                ensure_ascii=False,
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )
    baseline = json.loads(baseline_path.read_text(encoding="utf-8"))
    regressions: list[str] = []
    if int(report["case_count"]) < int(baseline["case_count"]):
        regressions.append("case_count")
    if float(report["pass_rate"]) < float(baseline["pass_rate"]):
        regressions.append("pass_rate")
    report["regressions"] = regressions
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 1 if regressions or report["passed"] != report["case_count"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
