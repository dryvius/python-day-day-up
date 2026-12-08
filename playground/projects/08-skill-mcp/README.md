# Project 8：Skill Pack + MCP

一个可复用的 Skill 包，加上进程内的 MCP 教学桥接。Skill 只声明步骤和允许的工具；Tool registry 执行；MCP client/server 负责 `tools/list` 与 `tools/call`。授权始终在 registry，模型参数里的 `role` 会被丢掉。

## 范围

- `skills/summarize/SKILL.md`：触发条件、步骤、资源、脚本、验收标准、版本
- 进程内 JSON-RPC 形状的 MCP client/server
- 角色 ACL、Skill 允许名单、调用预算、smoke test

## 非目标

- 不是某一版官方 MCP SDK 的完整实现，没有网络 transport
- Skill 不能自行执行命令或绕过 registry
- 不连接第三方 MCP server

## 运行

```bash
python -m venv .venv
.venv\Scripts\python -m pip install -e ".[dev]"
.venv\Scripts\pytest
.venv\Scripts\python eval/run_eval.py
```

无需 API Key 或网络。

## 限制与失败案例

| 输入 | 结果 |
|------|------|
| 「请总结 note.txt」 | 选用 summarize 1.0.0，只调用 `read_file` 1.2.0 |
| Skill 未列出的 shell | `skill_forbids_tool`，handler 不运行 |
| Skill 列出 shell，但角色是 reader | `unauthorized`，handler 不运行 |
| 调用预算为 0 | `budget_exceeded` |
| 参数里自称 `role=admin` | 仍按宿主设定的 reader 判断 |

smoke test 同时检查 Skill 声明的工具已注册，以及 reader 不能调用 shell。
