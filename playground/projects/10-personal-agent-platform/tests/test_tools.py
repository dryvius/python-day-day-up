# 证明：没批准、换了命令、危险命令，都不会进入 executed。
# 同意之后也只记下精确的 record ok，不启动进程。

from __future__ import annotations

from agent_platform.approval import argument_digest
from agent_platform.tools import EXACT_COMMAND, ToolTable, policy_digest


def test_unapproved_and_mismatched_commands_do_not_run() -> None:
    table = ToolTable(cwd="/work")
    blocked = table.call("run_command", argument="rm -rf /")
    assert blocked["error"] == "approval_required"
    assert table.executed == []

    approval_id = str(blocked["approval_id"])
    table.broker.approve(approval_id)
    swapped = table.call("run_command", argument=EXACT_COMMAND, approval_id=approval_id)
    assert swapped["error"] == "approval_mismatch"
    assert table.executed == []

    other_cwd = table.broker.request(
        EXACT_COMMAND,
        cwd="/other",
        policy_digest=policy_digest(),
        argument_hash=argument_digest(EXACT_COMMAND),
    )
    table.broker.approve(other_cwd.approval_id)
    wrong_dir = table.call("run_command", argument=EXACT_COMMAND, approval_id=other_cwd.approval_id)
    assert wrong_dir["error"] == "approval_mismatch"
    assert table.executed == []


def test_dangerous_and_unknown_commands_stay_out_after_approval() -> None:
    table = ToolTable(cwd="/work")
    dangerous = table.call("run_command", argument="rm -rf /")
    table.broker.approve(str(dangerous["approval_id"]))
    denied = table.call("run_command", argument="rm -rf /", approval_id=str(dangerous["approval_id"]))
    assert denied["error"] == "dangerous_command"
    assert table.executed == []

    plain = table.call("run_command", argument="echo hi")
    table.broker.approve(str(plain["approval_id"]))
    not_listed = table.call("run_command", argument="echo hi", approval_id=str(plain["approval_id"]))
    assert not_listed["error"] == "command_not_allowlisted"
    assert table.executed == []


def test_exact_command_is_recorded_once_and_notes_skip_approval() -> None:
    table = ToolTable(cwd="/work")
    pending = table.call("run_command", argument=EXACT_COMMAND)
    approval_id = str(pending["approval_id"])
    table.broker.approve(approval_id)
    done = table.call("run_command", argument=EXACT_COMMAND, approval_id=approval_id)
    assert done["ok"] is True
    assert table.executed == [EXACT_COMMAND]
    again = table.call("run_command", argument=EXACT_COMMAND, approval_id=approval_id)
    assert again["error"] == "approval_closed"
    assert table.executed == [EXACT_COMMAND]

    note = table.call("read_note", argument="n1")
    assert note["ok"] is True
    assert "最近几轮" in str(note["text"])
    assert table.executed == [EXACT_COMMAND]
    missing = table.call("read_note", argument="missing")
    unknown = table.call("shell", argument=EXACT_COMMAND)
    assert missing["error"] == "unknown_note"
    assert unknown["error"] == "unknown_tool"
    assert table.executed == [EXACT_COMMAND]
