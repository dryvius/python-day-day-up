# 这个文件在证明：长历史不会整段进入提示词，工作草稿和知识库也不会变成长期记忆。
# 全程不访问网络。写入、更新和遗忘都经过现有 MemoryStore。

from assistant import (
    Turn,
    WorkingMemory,
    assemble_context,
    clear_working,
    promote_knowledge,
    remember,
    update_memory,
)
from store import MemoryStore


def test_old_turns_stay_out_of_the_prompt() -> None:
    history = [
        Turn("user", "第一轮只存在于历史里的口令 ALPHA-EARLY"),
        Turn("assistant", "已记下这一轮，但不应进入后文的提示词。"),
        Turn("user", "中间一轮也要被窗口丢掉。"),
        Turn("assistant", "继续。"),
        Turn("user", "最近一轮要保留的口令 BETA-LATE"),
        Turn("assistant", "只保留最近这一问一答。"),
    ]
    report = assemble_context(
        history=history,
        working=WorkingMemory(goal="整理简历"),
        store=MemoryStore(),
        user_id="u1",
        knowledge=[],
        question="继续整理",
        history_window=2,
    )
    prompt = str(report["prompt"])
    assert "BETA-LATE" in prompt
    assert "ALPHA-EARLY" not in prompt
    assert report["omitted_turns"] == 4
    assert report["recent_turns"] == 2
    assert "省略更早的 4 轮" in prompt


def test_working_memory_is_not_stored() -> None:
    store = MemoryStore()
    goal = "本轮目标是整理简历 GAMMA-GOAL"
    report = assemble_context(
        history=[],
        working=WorkingMemory(goal=goal, scratch="只放在这一轮的草稿"),
        store=store,
        user_id="u1",
        knowledge=[],
        question="简历怎么改",
        history_window=0,
    )
    prompt = str(report["prompt"])
    assert goal in prompt
    assert "只放在这一轮的草稿" in prompt
    assert store.retrieve("u1") == []
    assert "没有放入提示词的历史" in prompt
    cleared = clear_working()
    assert cleared.goal == ""
    assert cleared.scratch == ""


def test_preference_and_knowledge_stay_in_different_buckets(tmp_path) -> None:
    store = MemoryStore(tmp_path / "m.json")
    item, reason = remember(
        store,
        user_id="u1",
        type="pref",
        text="偏好简洁中文 DELTA-PREF",
        source="user_confirm",
        confidence=0.95,
    )
    assert reason == "ok" and item is not None
    note = {"id": "py311", "key": "Python", "text": "课程要求 Python 3.11 EPSILON-KB"}
    report = assemble_context(
        history=[],
        working=WorkingMemory(goal="回答版本问题"),
        store=store,
        user_id="u1",
        knowledge=[note],
        question="本地 Python 版本够吗",
    )
    prompt = str(report["prompt"])
    assert "DELTA-PREF" in prompt
    assert "EPSILON-KB" in prompt
    assert report["knowledge_ids"] == ["py311"]
    assert all("EPSILON-KB" not in hit.text for hit in store.retrieve("u1"))
    rejected, reject_reason = promote_knowledge(store, "u1", note)
    assert rejected is None
    assert reject_reason == "untrusted_source"
    assert all("EPSILON-KB" not in hit.text for hit in store.retrieve("u1"))


def test_secrets_episodes_and_revoked_items_are_absent(tmp_path) -> None:
    store = MemoryStore(tmp_path / "m.json")
    secret, secret_reason = remember(
        store,
        user_id="u1",
        type="fact",
        text="password=secret",
        source="user_confirm",
        confidence=0.99,
    )
    episode, episode_reason = remember(
        store,
        user_id="u1",
        type="episode",
        text="今天心情像火箭",
        source="user_confirm",
        confidence=0.9,
    )
    assert secret is None and secret_reason == "sensitive_or_injection"
    assert episode is None and episode_reason == "type_not_allowed"
    fact, reason = remember(
        store,
        user_id="u1",
        type="fact",
        text="项目代号 Orion ZETA-FACT",
        source="user_confirm",
        confidence=0.9,
    )
    assert reason == "ok" and fact is not None
    assert store.revoke(fact.id) is True
    report = assemble_context(
        history=[Turn("user", "今天心情像火箭")],
        working=WorkingMemory(goal="只看还有效的记忆"),
        store=store,
        user_id="u1",
        knowledge=[],
        question="还记得什么",
    )
    prompt = str(report["prompt"])
    assert "ZETA-FACT" not in prompt
    assert "password=secret" not in prompt
    # 闲聊可以留在最近对话里，但不能因为出现过就进入长期库。
    assert "今天心情像火箭" in prompt
    assert store.retrieve("u1") == []


def test_invalid_update_keeps_the_old_preference(tmp_path) -> None:
    store = MemoryStore(tmp_path / "m.json")
    old, reason = remember(
        store,
        user_id="u1",
        type="pref",
        text="偏好简洁中文 DELTA-PREF",
        source="user_confirm",
        confidence=0.95,
    )
    assert reason == "ok" and old is not None
    blocked, blocked_reason = update_memory(
        store,
        old.id,
        user_id="u1",
        type="pref",
        text="password=next",
        source="user_confirm",
        confidence=0.99,
    )
    assert blocked is None and blocked_reason == "sensitive_or_injection"
    assert store.retrieve("u1")[0].text == "偏好简洁中文 DELTA-PREF"
    updated, update_reason = update_memory(
        store,
        old.id,
        user_id="u1",
        type="pref",
        text="偏好详细步骤 ETA-PREF",
        source="user_confirm",
        confidence=0.95,
    )
    assert update_reason == "ok" and updated is not None
    report = assemble_context(
        history=[],
        working=WorkingMemory(goal="按新偏好回答"),
        store=store,
        user_id="u1",
        knowledge=[],
        question="下一步怎么做",
    )
    prompt = str(report["prompt"])
    assert "ETA-PREF" in prompt
    assert "DELTA-PREF" not in prompt
    assert report["memory_ids"] == [updated.id]
