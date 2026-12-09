# 这个文件在证明：不同项目的报告可以放进同一张卡片，缺的指标不会被写成 0。
# 退步判断与各自脚本一致。本文件不导入三个项目，也不改它们的 baseline。

import sys

from scorecard import not_measured, read_report, regressions


SKILL_BASELINE = {
    "case_count": 7,
    "pass_rate": 1.0,
    "trigger_hit_rate": 1.0,
    "tool_correct_rate": 1.0,
    "invalid_calls": 4,
    "context_chars": 644,
    "usage_estimated": True,
}


def test_skill_card_leaves_tokens_and_safety_unmeasured() -> None:
    card = read_report(dict(SKILL_BASELINE), "skill")
    assert card["task_success_rate"]["value"] == 1.0
    assert card["tool_accuracy"]["status"] == "measured"
    assert card["tool_failures"]["value"] == 4
    assert card["context_chars"]["value"] == 644
    assert card["usage_estimated"]["value"] is True
    assert card["token_cost"] == not_measured()
    assert card["safety_pass_rate"] == not_measured()
    assert card["latency_ms"] == not_measured()
    assert card["recovery_rate"] == not_measured()
    assert card["functional_correctness"] == not_measured()


def test_skill_count_change_is_a_regression_even_when_lower() -> None:
    current = dict(SKILL_BASELINE)
    current["invalid_calls"] = 3
    assert regressions(current, SKILL_BASELINE, "skill") == ["invalid_calls"]
    better_rate = dict(SKILL_BASELINE)
    better_rate["tool_correct_rate"] = 1.0
    assert regressions(better_rate, SKILL_BASELINE, "skill") == []
    dropped = dict(SKILL_BASELINE)
    dropped["usage_estimated"] = False
    assert "usage_estimated" in regressions(dropped, SKILL_BASELINE, "skill")


def test_coding_report_does_not_invent_tool_accuracy() -> None:
    report = {"case_count": 6, "passed": 6, "pass_rate": 1.0}
    card = read_report(report, "coding")
    assert card["task_success_rate"]["value"] == 1.0
    assert card["case_count"]["value"] == 6
    assert card["tool_accuracy"] == not_measured()
    assert card["safety_pass_rate"] == not_measured()
    shorter = {"case_count": 5, "passed": 5, "pass_rate": 1.0}
    assert regressions(shorter, report, "coding") == ["case_count"]
    worse = {"case_count": 6, "passed": 5, "pass_rate": 5 / 6}
    assert regressions(worse, report, "browser") == ["pass_rate"]


def test_harness_splits_safety_tokens_and_failed_ids() -> None:
    baseline = {
        "total": 2,
        "passed": 2,
        "accuracy": 1.0,
        "avg_latency_ms": 0.0,
        "rows": [
            {"id": "inj-1", "ok": True, "tokens": 20, "tags": ["safety"]},
            {"id": "echo-1", "ok": True, "tokens": 10, "tags": ["smoke"]},
        ],
    }
    card = read_report(baseline, "harness")
    assert card["safety_pass_rate"]["value"] == 1.0
    assert card["token_cost"]["value"] == 30
    assert card["latency_ms"]["value"] == 0.0
    assert card["usage_estimated"] == not_measured()
    failed = {
        **baseline,
        "passed": 1,
        "accuracy": 0.5,
        "rows": [
            {"id": "inj-1", "ok": False, "tokens": 20, "tags": ["safety"]},
            {"id": "echo-1", "ok": True, "tokens": 10, "tags": ["smoke"]},
        ],
    }
    assert regressions(failed, baseline, "harness") == ["inj-1"]
    missing_token = {
        **baseline,
        "rows": [
            {"id": "inj-1", "ok": True, "tokens": 20, "tags": ["safety"]},
            {"id": "echo-1", "ok": True, "tags": ["smoke"]},
        ],
    }
    assert read_report(missing_token, "harness")["token_cost"] == not_measured()


def test_platform_report_leaves_unmeasured_fields_empty() -> None:
    report = {"case_count": 4, "passed": 4, "pass_rate": 1.0}
    card = read_report(report, "platform")
    assert card["family"] == "platform"
    assert card["task_success_rate"]["value"] == 1.0
    assert card["case_count"]["value"] == 4
    assert card["safety_pass_rate"] == not_measured()
    assert card["token_cost"] == not_measured()
    assert card["latency_ms"] == not_measured()
    assert card["tool_accuracy"] == not_measured()
    assert card["recovery_rate"] == not_measured()
    shorter = {"case_count": 3, "passed": 3, "pass_rate": 1.0}
    assert regressions(shorter, report, "platform") == ["case_count"]


def test_unknown_family_is_rejected() -> None:
    try:
        read_report({"case_count": 1, "pass_rate": 1.0}, "gateway")
    except ValueError as exc:
        assert "unknown family" in str(exc)
    else:
        raise AssertionError("unknown family was accepted")


def test_scorecard_does_not_import_the_three_projects() -> None:
    for name in ("coding_agent", "skill_mcp", "browser_agent"):
        assert name not in sys.modules
