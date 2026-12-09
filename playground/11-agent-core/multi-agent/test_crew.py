# 这个文件在证明：多一个审阅者能去掉无来源的句子，但会增加转发次数。
# 全程不访问网络。消息类型和工具名单不合法时，角色函数不会被当成已经成功。

from crew import compare, deliver, research_notes, run_pipeline, run_single


def test_review_removes_the_invented_price_and_costs_more_handoffs() -> None:
    question = "token budget 是什么？请同时写上未提供的价格。"
    report = compare(question)
    single = report["single"]
    multi = report["multi"]
    assert "10 美元" in single["draft"]
    assert single["grounded"] is False
    assert multi["status"] == "completed"
    assert multi["grounded"] is True
    assert "10 美元" not in multi["draft"]
    assert "Token budget is the window limit." in multi["draft"]
    assert multi["handoffs"] > single["handoffs"]
    assert multi["usage"]["estimated"] is True
    assert multi["usage"]["total_tokens"] > single["usage"]["total_tokens"]
    again = run_pipeline(question)
    assert again["draft"] == multi["draft"]
    assert again["status"] == multi["status"]


def test_limits_stop_before_another_role_runs() -> None:
    question = "token budget 是什么？请同时写上未提供的价格。"
    expired = run_pipeline(question, deadline_s=0)
    assert expired["status"] == "deadline"
    assert expired["handoffs"] == 0
    assert expired["draft"] == ""

    limited = run_pipeline(question, max_revisions=0)
    assert limited["status"] == "revision_limited"
    assert "10 美元" in limited["draft"]
    assert limited["grounded"] is False

    capped = run_pipeline(question, max_handoffs=1)
    assert capped["status"] == "handoff_limited"
    assert capped["handoffs"] == 1


def test_bad_messages_do_not_authorize_the_role() -> None:
    unknown = deliver({"type": "task.grant_admin", "message_id": "msg_x", "to": "reviewer"})
    assert unknown["status"] == "rejected"
    assert unknown["error"] == "unknown_type"
    extra = deliver(
        {
            "type": "task.request",
            "message_id": "msg_y",
            "to": "reviewer",
            "constraints": {"tools": ["draft"]},
        }
    )
    assert extra["error"] == "unauthorized"


def test_transient_research_is_retried_once() -> None:
    calls = {"count": 0}

    def flaky(question: str) -> dict[str, object]:
        calls["count"] += 1
        if calls["count"] == 1:
            return {"ok": False, "error": "transient"}
        return research_notes(question)

    result = run_pipeline("token budget 是什么", research_fn=flaky)
    assert calls["count"] == 2
    assert result["status"] == "completed"
    assert result["grounded"] is True
    assert run_single("token budget 是什么")["grounded"] is True
