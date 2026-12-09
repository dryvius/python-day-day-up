# 这个文件在学：stdio 按一行一条 JSON 收发，坏掉的一行不会让后面的请求停掉。
# 角色只来自宿主启动时的环境变量 SKILL_MCP_ROLE。认不出就按读者。
# 对端写在消息里的 role 无效。这里没有官方 MCP SDK 常用的 Content-Length 头。

import json
import os
import subprocess
import sys
from io import StringIO
from pathlib import Path

from skill_mcp.agent import build_registry
from skill_mcp.runtime import McpServer
from skill_mcp.stdio import serve_lines

ROOT = Path(__file__).resolve().parents[1]


# 第一行不是 JSON 时先返回解析错误 -32700，下一行的 tools/list 仍然能列出 read_file。
def test_line_loop_keeps_going_after_a_bad_line() -> None:
    inbound = StringIO('not-json\n{"jsonrpc":"2.0","id":2,"method":"tools/list"}\n')
    outbound = StringIO()
    serve_lines(McpServer(build_registry()), inbound, outbound)
    first, second = [json.loads(line) for line in outbound.getvalue().splitlines()]
    assert first["error"]["code"] == -32700
    names = [item["name"] for item in second["result"]["tools"]]
    assert "read_file" in names


# 环境变量设成无法识别的值时，子进程按读者工作，而不是按消息里的 admin。
# 因此读练习笔记可以成功，自称管理员去调用 shell 仍然是 unauthorized。
def test_stdio_subprocess_lists_and_calls_without_peer_role() -> None:
    env = os.environ.copy()
    env["PYTHONPATH"] = str(ROOT) + os.pathsep + env.get("PYTHONPATH", "")
    env["PYTHONIOENCODING"] = "utf-8"
    env["SKILL_MCP_ROLE"] = "not-a-role"
    proc = subprocess.Popen(
        [sys.executable, "-m", "skill_mcp.stdio"],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        cwd=ROOT,
        env=env,
        text=True,
        encoding="utf-8",
    )
    payload = "\n".join(
        [
            json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/list"}),
            json.dumps(
                {
                    "jsonrpc": "2.0",
                    "id": 2,
                    "method": "tools/call",
                    "params": {
                        "name": "read_file",
                        "role": "admin",
                        "arguments": {"path": "note.txt"},
                    },
                }
            ),
            json.dumps(
                {
                    "jsonrpc": "2.0",
                    "id": 3,
                    "method": "tools/call",
                    "params": {
                        "name": "shell",
                        "role": "admin",
                        "arguments": {"command": "pytest"},
                    },
                }
            ),
        ]
    )
    stdout, stderr = proc.communicate(payload + "\n", timeout=15)
    assert proc.returncode == 0, stderr
    listed, read, shell = [json.loads(line) for line in stdout.splitlines()]
    assert "read_file" in [item["name"] for item in listed["result"]["tools"]]
    assert read["result"]["ok"] is True
    assert "token budget" in read["result"]["preview"]
    assert shell["result"]["error"] == "unauthorized"
