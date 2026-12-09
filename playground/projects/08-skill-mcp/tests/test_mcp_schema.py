# 这个文件在学：列出工具时会带上参数说明书，缺字段或类型不对时处理函数不运行。
# 连接角色在客户端创建时绑定。消息参数里的 role 改不了它。
# 这是教学用的 JSON-RPC 形状，不是官方 MCP SDK。

import pytest

from skill_mcp import StateError
from skill_mcp.agent import build_registry
from skill_mcp.runtime import McpClient, McpServer


# read_file 要求 path 是字符串。空参数或数字 path 都算非法，名册调用次数保持为 0。
# 参数里多写 role=admin 只是多余字段，真正执行的仍是读者连接上的读文件。
def test_list_includes_schema_and_bad_arguments_never_run() -> None:
    registry = build_registry()
    client = McpClient(McpServer(registry), role="reader")
    listed = {item["name"]: item for item in client.list_tools()}
    schema = listed["read_file"]["inputSchema"]
    assert schema["required"] == ["path"]
    assert schema["properties"]["path"]["type"] == "string"

    missing = client.call_tool("read_file", {})
    assert missing["error"] == "invalid_arguments"
    wrong_type = client.call_tool("read_file", {"path": 12})
    assert wrong_type["error"] == "invalid_arguments"
    assert registry.calls == []

    allowed = client.call_tool("read_file", {"path": "note.txt", "role": "admin"})
    assert allowed["ok"] is True
    assert registry.calls == ["read_file"]


# JSON-RPC 的 params.role=admin 会被丢掉，shell 仍按读者拒绝，错误是 unauthorized。
# 同一台服务上角色已经绑定成读者，再拿管理员去连会报 role_already_bound。
def test_params_role_cannot_upgrade_the_connection() -> None:
    registry = build_registry()
    server = McpServer(registry)
    McpClient(server, role="reader")
    response = server.handle(
        {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "tools/call",
            "params": {"name": "shell", "role": "admin", "arguments": {"command": "pytest"}},
        }
    )
    result = response["result"]
    assert result["error"] == "unauthorized"
    assert registry.calls == []
    with pytest.raises(StateError, match="role_already_bound"):
        McpClient(server, role="admin")
