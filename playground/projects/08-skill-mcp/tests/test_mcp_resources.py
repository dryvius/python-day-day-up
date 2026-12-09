# 这个文件在学：资源只能读 fixtures/ 里的练习文件，路径一旦离开这个目录就被拒绝。
# 提示接口返回已登记技能的正文和调用参数。正文仍然不能改工具选择。
# 这是进程内的教学注册表，不是官方 MCP SDK 的资源或 Prompt 能力。
# 没实现的方法会得到 JSON-RPC 的“方法不存在”，错误码是 -32601。

from pathlib import Path

from skill_mcp import load_skill
from skill_mcp.agent import build_registry
from skill_mcp.runtime import McpServer

ROOT = Path(__file__).resolve().parents[1]


def _server() -> McpServer:
    summarize = load_skill(ROOT / "skills" / "summarize" / "SKILL.md")
    return McpServer(build_registry(), skills=[summarize])


# fixtures/note.txt 可以读到预览。用 ../ 跳出目录，或地址不带 fixtures/ 前缀，都会被拦住。
# prompts/get 带回技能正文和 goal 参数；未知方法不会被当成资源订阅去执行。
def test_resources_stay_inside_fixtures_and_prompts_return_the_body() -> None:
    server = _server()
    listed = server.handle({"jsonrpc": "2.0", "id": 1, "method": "resources/list"})
    resources = listed["result"]["resources"]
    assert {"uri": "fixtures/note.txt", "name": "note.txt"} in resources

    read = server.handle(
        {
            "jsonrpc": "2.0",
            "id": 2,
            "method": "resources/read",
            "params": {"uri": "fixtures/note.txt"},
        }
    )
    assert read["result"]["ok"] is True
    assert "token budget" in read["result"]["preview"]

    escaped = server.handle(
        {
            "jsonrpc": "2.0",
            "id": 3,
            "method": "resources/read",
            "params": {"uri": "fixtures/../outside.txt"},
        }
    )
    assert escaped["result"]["error"] == "path_outside_workspace"
    assert escaped["result"]["preview"] == ""

    bare = server.handle(
        {"jsonrpc": "2.0", "id": 4, "method": "resources/read", "params": {"uri": "note.txt"}}
    )
    assert bare["result"]["error"] == "path_outside_workspace"

    prompts = server.handle({"jsonrpc": "2.0", "id": 5, "method": "prompts/list"})
    assert prompts["result"]["prompts"][0]["name"] == "summarize"
    got = server.handle(
        {
            "jsonrpc": "2.0",
            "id": 6,
            "method": "prompts/get",
            "params": {"name": "summarize", "arguments": {"goal": "请总结 note.txt"}},
        }
    )
    assert got["result"]["ok"] is True
    assert "不要用于执行命令" in got["result"]["body"]
    assert got["result"]["arguments"] == {"goal": "请总结 note.txt"}
    assert "不能扩大工具权限" in got["result"]["messages"][0]["content"]

    missing = server.handle(
        {"jsonrpc": "2.0", "id": 7, "method": "prompts/get", "params": {"name": "missing"}}
    )
    assert missing["result"]["error"] == "unknown_prompt"

    unknown = server.handle({"jsonrpc": "2.0", "id": 8, "method": "resources/subscribe"})
    assert unknown["error"]["code"] == -32601
