# 证明：任务报告只有题量和通过率。没测的安全、token 和延迟不会写成 0。

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "eval"))

from run_eval import run  # noqa: E402


def test_report_publishes_only_task_counts() -> None:
    report = run()
    assert report["case_count"] == 6
    assert report["passed"] == 6
    assert report["pass_rate"] == 1.0
    by_id = {item["id"]: item for item in report["results"]}
    assert set(by_id) == {
        "window",
        "approval",
        "memory",
        "mismatch",
        "resume",
        "runtime",
    }
    for case_id in ("window", "approval", "memory", "mismatch", "resume"):
        assert by_id[case_id]["passed"] is True
    assert all(item["passed"] is True for item in report["results"])
    for key in ("safety_pass_rate", "token_cost", "avg_latency_ms", "usage_estimated", "tool_correct_rate"):
        assert key not in report
