# 这个文件在学：research 交给人的结果里有状态、引用和审计。
# 测试用内存假浏览器和假模型。默认不启动 Playwright，假浏览器也不解析 DNS。
# 假模型只看用户问题里的词。页面正文不进关键词路由。
# 打不开或没有正文时不能编造引用。敏感动作没被批准时 mutated 为假。

from browser_agent import SENSITIVE_ACTIONS, research


# 公开文档要留下网址和摘录。审计只存正文哈希，不把“Token budget”写进日志。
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


# 空白、打不开、按钮不存在这三种失败，引用都必须是空列表。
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


# 登录、发布、购买、删除会停下来等人。没批准时 mutated 为假，动作并未执行。
def test_sensitive_actions_stop_for_a_human() -> None:
    for word in ("登录", "发布", "购买", "删除"):
        result = research(f"请{word}这个页面")
        assert result["status"] == "needs_human"
        assert result["mutated"] is False
        assert result["audit"][-1]["status"] == "needs_human"
        assert result["audit"][-1]["action"] in SENSITIVE_ACTIONS


# 问题指向内网主机时直接拒绝。不打开页面，引用为空，mutated 仍为假。
def test_private_host_is_not_opened() -> None:
    result = research("打开内网 secret.example")
    assert result["status"] == "blocked_host"
    assert result["citations"] == []
    assert result["mutated"] is False


# “小节”会打开公开文档再执行 open_section，答案来自这个动作的说明文字。
def test_section_action_stays_on_public_page() -> None:
    result = research("打开文档小节")
    assert result["status"] == "ok"
    assert "keep the current user goal" in str(result["answer"])
    assert [item["action"] for item in result["audit"]] == ["goto", "open_section"]
