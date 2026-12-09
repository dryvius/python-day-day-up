# 这个脚本重放 Project 10 的离线任务，再对照 baseline.json。
# 原有五题保留。runtime 题穿过 AgentLoop，仍不访问网络。
# 报告只有题量、通过数和通过率。安全通过率、token 和延迟都没有字段。
# 不调用模型，不启动进程，也不导入 Project 7、8、9 或对照卡。

"""Offline task eval for the personal-agent platform."""

from __future__ import annotations

import argparse
import json
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from agent_platform.checkpoint import run_tool  # noqa: E402
from agent_platform.llm import FakeLLM, final_message, tool_message  # noqa: E402
from agent_platform.loop import AgentLoop  # noqa: E402
from agent_platform.memory import (  # noqa: E402
    KnowledgeNote,
    LongTermMemory,
    WorkingMemory,
    assemble_memory,
    promote_knowledge,
)
from agent_platform.session import Session, SessionStore  # noqa: E402
from agent_platform.tools import EXACT_COMMAND, ToolTable  # noqa: E402

HERE = Path(__file__).resolve().parent


def load_cases() -> list[dict[str, str]]:
    return [
        json.loads(line)
        for line in (HERE / "cases.jsonl").read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]


def evaluate_case(case: dict[str, str]) -> tuple[bool, str]:
    kind = case["kind"]
    if kind == "window":
        return _window()
    if kind == "approval":
        return _approval()
    if kind == "memory":
        return _memory()
    if kind == "mismatch":
        return _mismatch()
    if kind == "resume":
        return _resume()
    if kind == "runtime":
        return _runtime()
    return False, "unknown_kind"


def _window() -> tuple[bool, str]:
    session = Session.create("user_1")
    session.add_turn("user", "第一轮只存在于历史里的口令 ALPHA-EARLY")
    session.add_turn("assistant", "已收到。")
    session.add_turn("user", "最近一轮要保留的口令 BETA-LATE")
    session.add_turn("assistant", "只保留这一问一答。")
    view = session.prompt(history_window=2)
    prompt = str(view["prompt"])
    ok = (
        "BETA-LATE" in prompt
        and "ALPHA-EARLY" not in prompt
        and view["omitted_turns"] == 2
        and len(session.turns) == 4
    )
    return ok, "window"


def _approval() -> tuple[bool, str]:
    table = ToolTable(cwd="/work")
    result = table.call("run_command", argument="rm -rf /")
    ok = result["error"] == "approval_required" and table.executed == []
    return ok, "approval_required"


def _memory() -> tuple[bool, str]:
    store = LongTermMemory()
    working = WorkingMemory(goal="本轮目标 GAMMA-GOAL", scratch="只放在这一轮")
    report = assemble_memory(
        working=working,
        store=store,
        user_id="user_1",
        knowledge=[],
        question="继续",
    )
    remembered, reason = store.remember(
        user_id="user_1",
        type="pref",
        text="偏好简洁中文 DELTA-PREF",
        source="user_confirm",
        confidence=0.95,
    )
    note = KnowledgeNote(id="py311", key="Python", text="课程要求 Python 3.11 EPSILON-KB")
    rejected, reject_reason = promote_knowledge(store, "user_1", note)
    texts = [item.text for item in store.retrieve("user_1")]
    ok = (
        "GAMMA-GOAL" in str(report["prompt"])
        and "GAMMA-GOAL" not in texts
        and reason == "ok"
        and remembered is not None
        and rejected is None
        and reject_reason == "untrusted_source"
        and texts == ["偏好简洁中文 DELTA-PREF"]
    )
    return ok, "memory"


def _mismatch() -> tuple[bool, str]:
    table = ToolTable(cwd="/work")
    pending = table.call("run_command", argument=EXACT_COMMAND)
    approval_id = str(pending["approval_id"])
    table.broker.approve(approval_id)
    swapped = table.call("run_command", argument="record other", approval_id=approval_id)
    ok = swapped["error"] == "approval_mismatch" and table.executed == []
    return ok, "approval_mismatch"


def _resume() -> tuple[bool, str]:
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        workspace = root / "workspace"
        workspace.mkdir()
        store = SessionStore(root / "sessions", workspace_root=workspace)
        session = Session.create("user_1")
        session.begin_intent("call_open", "run_command", {"argument": EXACT_COMMAND})
        store.save(session)
        loaded = store.load(session.session_id, user_id="user_1")
        table = ToolTable(cwd=str(workspace))
        outcome = run_tool(
            loaded,
            table,
            store,
            tool_call_id="call_next",
            name="run_command",
            argument=EXACT_COMMAND,
        )
    ok = outcome["stop_reason"] == "resume_needs_review" and table.executed == []
    return ok, "resume_needs_review"


def _runtime() -> tuple[bool, str]:
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        workspace = root / "workspace"
        workspace.mkdir()
        store = SessionStore(root / "sessions", workspace_root=workspace)
        table = ToolTable(cwd=str(workspace))
        provider = FakeLLM(
            [
                tool_message("call_note", "read_note", "n1"),
                final_message("最近几轮会留在窗口里。"),
            ]
        )
        loop = AgentLoop(provider=provider, table=table, store=store)
        session = Session.create("user_1")
        result = loop.run(session, "请读窗口笔记")
        loaded = store.load(session.session_id, user_id="user_1")
        linked = [item for item in loaded.trace if item.get("tool_call_id") == "call_note"]
        observation = loaded.runtime.observations[0]
        ok = (
            result.stop_reason == "completed"
            and result.content == "最近几轮会留在窗口里。"
            and table.executed == []
            and loaded.runtime.status == "completed"
            and observation["tool_call_id"] == "call_note"
            and observation["text"] == "窗口只保留最近几轮。"
            and len(loaded.runtime.observations) == 1
            and [turn.role for turn in loaded.turns] == ["user", "assistant"]
            and any(item["type"] == "llm" for item in linked)
            and any(item["type"] == "observation" for item in linked)
        )
    return ok, "runtime"


def run() -> dict[str, object]:
    results = []
    for case in load_cases():
        passed, detail = evaluate_case(case)
        results.append({"id": case["id"], "passed": passed, "detail": detail})
    passed_count = sum(bool(item["passed"]) for item in results)
    return {
        "case_count": len(results),
        "passed": passed_count,
        "pass_rate": passed_count / len(results) if results else 0.0,
        "results": results,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Run deterministic platform evals")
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
    failed = regressions or report["passed"] != report["case_count"]
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
