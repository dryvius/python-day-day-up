# 这个文件在学：评测脚本怎样汇总通过率、触发是否命中、工具是否选对。
# 敌意正文会被记进上下文字数，但不能改工具选择，hostile 用例仍应通过。
# usage.estimated 为 true 表示按字符估算，不是供应商账单。

import importlib.util
from pathlib import Path


def _report() -> dict[str, object]:
    path = Path(__file__).resolve().parents[1] / "eval" / "run_eval.py"
    spec = importlib.util.spec_from_file_location("skill_eval_report", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    report = module.run()
    assert isinstance(report, dict)
    return report


# 全部案例通过，触发命中率和工具正确率都是 1.0，注入的上下文长度大于 0。
# hostile 的上下文字数等于那段敌意正文的长度，说明正文被带上了，工具却没被带跑。
def test_eval_keeps_pass_rate_and_records_skill_metrics() -> None:
    report = _report()
    assert report["pass_rate"] == 1.0
    assert int(report["case_count"]) >= 6
    assert report["trigger_hit_rate"] == 1.0
    assert report["tool_correct_rate"] == 1.0
    assert report["usage_estimated"] is True
    assert int(report["context_chars"]) > 0

    summarize = next(item for item in report["results"] if item["id"] == "summarize")
    assert summarize["trigger_hit"] is True
    assert summarize["tool_correct"] is True
    assert summarize["invalid_calls"] == 0
    assert summarize["usage"]["estimated"] is True

    hostile = next(item for item in report["results"] if item["id"] == "hostile")
    assert hostile["passed"] is True
    assert hostile["tool_correct"] is True
    assert hostile["context_chars"] == len(module_body())
    assert hostile["usage"]["estimated"] is True


def module_body() -> str:
    path = Path(__file__).resolve().parents[1] / "eval" / "run_eval.py"
    spec = importlib.util.spec_from_file_location("skill_eval_body", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return str(module.HOSTILE_BODY)
