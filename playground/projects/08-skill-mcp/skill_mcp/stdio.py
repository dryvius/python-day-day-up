# 这个文件在学：一行一个 JSON 的简易往返，方便本机把请求写进标准输入、从标准输出读响应。
# 角色来自启动本进程时宿主设置的环境变量，对端发来的一行改不了这个角色。
# 未知角色会落回 reader，而不是变成管理员。
# 这不是官方 MCP 的 stdio 帧格式，也不是 HTTP 服务。

"""One JSON object per line. Not official MCP stdio framing, and not HTTP.

The host sets SKILL_MCP_ROLE when it starts this process. A line from the peer
cannot change that role.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from typing import TextIO

from skill_mcp.agent import build_registry
from skill_mcp.runtime import McpServer, load_skill

HOST_ROLES = frozenset({"reader", "editor", "admin"})


# 读取宿主启动时留下的角色。不在允许集合里就当 reader，避免空值变成高权限。
def host_role() -> str:
    """Role from the host launch environment. Unknown values stay reader."""
    role = os.environ.get("SKILL_MCP_ROLE", "").strip()  # stdio 角色来自宿主环境变量
    if role not in HOST_ROLES:
        return "reader"
    return role


# 组装教学用的进程内服务：加载摘要技能，并按宿主角色绑定一次。
def teaching_server() -> McpServer:
    root = Path(__file__).resolve().parents[1]
    skill = load_skill(root / "skills" / "summarize" / "SKILL.md")
    server = McpServer(build_registry(), skills=[skill])
    server.bind_role(host_role())
    return server


# 逐行读入、逐行写出。空行跳过；每条响应都单独成行并立刻刷出。
def serve_lines(server: McpServer, inbound: TextIO, outbound: TextIO) -> None:
    for raw in inbound:
        line = raw.strip()
        if not line:
            continue
        outbound.write(json.dumps(response_for_line(server, line), ensure_ascii=False))
        outbound.write("\n")
        outbound.flush()


# 把一行变成一条响应。解析失败或不是对象时返回协议错误，不改服务器上的角色。
def response_for_line(server: McpServer, line: str) -> dict[str, object]:
    try:
        message = json.loads(line)
    except json.JSONDecodeError:
        return {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "parse_error"}}
    if not isinstance(message, dict):
        return {"jsonrpc": "2.0", "id": None, "error": {"code": -32600, "message": "invalid_request"}}
    return server.handle(message)


# 用标准输入输出跑教学服务。角色只在启动时从环境变量绑定一次。
def main() -> None:
    serve_lines(teaching_server(), sys.stdin, sys.stdout)


if __name__ == "__main__":
    main()
