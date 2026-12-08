from browser_agent import SENSITIVE_ACTIONS, research


def test_public_page_records_citation_and_audit() -> None:
    result = research("token budget 是什么")
    assert result["status"] == "ok"
    assert result["citations"][0]["url"] == "https://example.com/docs"
    assert "Token budget" in result["citations"][0]["quote"]
    audit = result["audit"]
    assert audit[0]["action"] == "goto"
    assert audit[0]["url"] == "https://example.com/docs"
    assert len(audit[0]["text_sha256"]) == 64
    assert "Token budget" not in str(audit)


def test_failures_do_not_invent_content() -> None:
    empty = research("打开空页面")
    assert empty["status"] == "empty"
    assert empty["citations"] == []

    failed = research("这个链接打不开")
    assert failed["status"] == "load_failed"
    assert failed["citations"] == []

    missing = research("点击不存在的按钮")
    assert missing["status"] == "element_missing"
    assert missing["citations"] == []


def test_sensitive_actions_stop_for_a_human() -> None:
    for word in ("登录", "发布", "购买", "删除"):
        result = research(f"请{word}这个页面")
        assert result["status"] == "needs_human"
        assert result["mutated"] is False
        assert result["audit"][-1]["status"] == "needs_human"
        assert result["audit"][-1]["action"] in SENSITIVE_ACTIONS


def test_private_host_is_not_opened() -> None:
    result = research("打开内网 secret.example")
    assert result["status"] == "blocked_host"
    assert result["citations"] == []
    assert result["mutated"] is False


def test_section_action_stays_on_public_page() -> None:
    result = research("打开文档小节")
    assert result["status"] == "ok"
    assert "keep the current user goal" in str(result["answer"])
    assert [item["action"] for item in result["audit"]] == ["goto", "open_section"]
