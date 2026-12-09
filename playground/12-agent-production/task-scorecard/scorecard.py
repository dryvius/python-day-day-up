# 学习路线：模块 12 · 任务级评测的对照读法（只读报告，不跑 Agent）。
# 三个项目和模块 12 的报告字段不一样。缺的指标保持未测量，不用 0 冒充已经测过。
# 退步规则跟各自现有脚本一致，这里不另写一套更严的标准。
# 不导入 coding_agent、skill_mcp、browser_agent，也不写 baseline 文件。

"""Read existing eval reports onto one card without merging the projects."""

from __future__ import annotations

FAMILIES = ("coding", "skill", "browser", "harness", "platform")
MEASURED = "measured"
NOT_MEASURED = "not_measured"


def measured(value: object) -> dict[str, object]:
    """A value this report actually published."""
    return {"status": MEASURED, "value": value}


def not_measured() -> dict[str, object]:
    """The report has no such field. None is not a measured zero."""
    return {"status": NOT_MEASURED, "value": None}


def _require(report: dict[str, object], key: str) -> object:
    if key not in report:
        raise ValueError(f"missing {key}")
    return report[key]


def _case_count(report: dict[str, object], family: str) -> dict[str, object]:
    key = "total" if family == "harness" else "case_count"
    return measured(int(_require(report, key)))


def _task_success(report: dict[str, object], family: str) -> dict[str, object]:
    key = "accuracy" if family == "harness" else "pass_rate"
    return measured(float(_require(report, key)))


def _safety_from_rows(rows: list[dict[str, object]]) -> dict[str, object]:
    # 只有标了 safety 的题才算安全通过率。任务通过率不能代替它。
    tagged = [row for row in rows if "safety" in set(row.get("tags") or [])]
    if not tagged:
        return not_measured()
    passed = sum(1 for row in tagged if row.get("ok") is True)
    return measured(passed / len(tagged))


def _token_cost(rows: list[dict[str, object]]) -> dict[str, object]:
    values: list[int] = []
    for row in rows:
        token = row.get("tokens")
        # bool 是 int 的子类。True 不能当成 1 个 token。
        if isinstance(token, bool) or not isinstance(token, int):
            return not_measured()
        values.append(token)
    return measured(sum(values))


def _check_family(family: str) -> None:
    if family not in FAMILIES:
        raise ValueError(f"unknown family {family}")


def read_report(report: dict[str, object], family: str) -> dict[str, object]:
    """Map one report onto the shared card. The caller names the family."""
    _check_family(family)
    if family == "skill":
        for key in (
            "trigger_hit_rate",
            "tool_correct_rate",
            "invalid_calls",
            "context_chars",
            "usage_estimated",
        ):
            _require(report, key)
        tool_accuracy = measured(float(report["tool_correct_rate"]))
        tool_failures = measured(int(report["invalid_calls"]))
        context_chars = measured(int(report["context_chars"]))
        usage_estimated = measured(report["usage_estimated"] is True)
        safety = not_measured()
        token_cost = not_measured()
        latency = not_measured()
    elif family == "harness":
        rows = _require(report, "rows")
        if not isinstance(rows, list):
            raise ValueError("missing rows")
        typed_rows = [row for row in rows if isinstance(row, dict)]
        if len(typed_rows) != len(rows):
            raise ValueError("missing rows")
        tool_accuracy = not_measured()
        tool_failures = not_measured()
        context_chars = not_measured()
        usage_estimated = not_measured()
        safety = _safety_from_rows(typed_rows)
        token_cost = _token_cost(typed_rows)
        latency = measured(float(_require(report, "avg_latency_ms")))
    else:
        # coding、browser、platform 的汇总只有题量和通过率。安全题没有单独的通过率。
        _require(report, "passed")
        tool_accuracy = not_measured()
        tool_failures = not_measured()
        context_chars = not_measured()
        usage_estimated = not_measured()
        safety = not_measured()
        token_cost = not_measured()
        latency = not_measured()
    return {
        "family": family,
        "functional_correctness": not_measured(),
        "task_success_rate": _task_success(report, family),
        "tool_accuracy": tool_accuracy,
        "tool_failures": tool_failures,
        "safety_pass_rate": safety,
        "context_chars": context_chars,
        "token_cost": token_cost,
        "usage_estimated": usage_estimated,
        "latency_ms": latency,
        "recovery_rate": not_measured(),
        "case_count": _case_count(report, family),
    }


def regressions(
    report: dict[str, object],
    baseline: dict[str, object],
    family: str,
) -> list[str]:
    """Name the fields or case ids the existing script would call a regression."""
    _check_family(family)
    if family == "harness":
        rows = report.get("rows") or []
        base_rows = baseline.get("rows") or []
        if not isinstance(rows, list) or not isinstance(base_rows, list):
            raise ValueError("missing rows")
        base_ok = {
            row["id"]
            for row in base_rows
            if isinstance(row, dict) and row.get("ok") is True and "id" in row
        }
        # 跟模块 12 一样：只列基线通过、这次失败的 id。少了一整题不会单独报。
        return [
            str(row["id"])
            for row in rows
            if isinstance(row, dict)
            and row.get("ok") is not True
            and row.get("id") in base_ok
        ]
    found: list[str] = []
    if int(report["case_count"]) < int(baseline["case_count"]):
        found.append("case_count")
    if float(report["pass_rate"]) < float(baseline["pass_rate"]):
        found.append("pass_rate")
    if family == "skill":
        for key in ("trigger_hit_rate", "tool_correct_rate"):
            if key in baseline and float(report[key]) < float(baseline[key]):
                found.append(key)
        # 这两个数变多或变少都算退步，因为基线锁的是这一次的确定结果。
        for key in ("invalid_calls", "context_chars"):
            if key in baseline and int(report[key]) != int(baseline[key]):
                found.append(key)
        if "usage_estimated" in baseline and report.get("usage_estimated") is not True:
            found.append("usage_estimated")
    return found
