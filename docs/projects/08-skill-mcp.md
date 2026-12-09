# Project 8：Skill Pack + MCP

> 状态：`实战说明 + 参考实现已齐`（仓库参考实现：[`playground/projects/08-skill-mcp/`](../../playground/projects/08-skill-mcp/)）
> 建议时机：Project 5 的 Registry 与 MCP bridge 已经能讲清之后
> 建议工时：10～16 小时
> 运行环境：Python ≥ 3.11 · 进程内教学桥接，不要求官方 MCP SDK
> 说明：下文里程碑 / 验收中的 `[ ]` 是**学习者自检清单**。

## 项目目标

把「怎么做」放进可版本化的 Skill，把「做什么」留在 Tool registry，再用一个最小 MCP client/server 发现和调用工具。Skill 不能成为第二套执行器。

## 你将练习到的能力

| 模块 | 知识点 |
|------|--------|
| 11 | 工具 schema 版本、ACL |
| 12 | smoke 评测、配置版本 |
| 专题 | [Skill 工程](../topics/skills-engineering.md) · [协议](../topics/agent-protocols.md) · [MCP](../topics/mcp.md) |

## 需求概述

### 功能

1. 至少一个 Skill 包：触发条件、步骤、资源、脚本、验收标准、版本。
2. `tools/list` 与 `tools/call` 的进程内消息。
3. 宿主固定角色；模型参数和 JSON-RPC 里的 `role` 都无效。`tools/list` 带教学用的 JSON Schema，`tools/call` 在 handler 之前校验。`resources/*` 只读 `fixtures/`，`prompts/*` 只返回 Skill 正文和参数。stdio 是一行一条 JSON，角色来自启动时的 `SKILL_MCP_ROLE`。这是教学注册表，不是官方 MCP SDK。
4. Skill 允许名单和角色 ACL 同时生效。Skill 正文会进入上下文，但是不可信数据，不能改变工具选择或权限。可选的 `description`、`permissions`、`requires`、`examples` 缺省时旧文件仍能解析。`permissions` 不能绕过角色 ACL。依赖未加载时登记失败。触发词冲突会单独报告，`select_skill` 仍返回第一个命中项。
5. smoke test 证明声明的工具已注册，且未授权工具不会执行。评测在通过率之外记录触发命中、工具是否正确、无效调用、正文字符数，以及 Fake 用量的 `estimated`。

### 非目标

- 不做 Streamable HTTP，不实现官方 Content-Length stdio，不宣称兼容某一版官方 SDK。
- 不从 Skill 正文里 `exec` 代码。
- 默认 `pytest` 排除 `live`。httpx 只放在可选 extra `live`，不进入 `.[dev]` 和默认 CI。
- FakeLLM 记录字符估算用量，`estimated` 为 true。这不是供应商账单。
- `OpenAICompatibleProvider` 在缺少 `LLM_API_KEY`、`LLM_BASE_URL` 或 `LLM_MODEL` 时不会发请求。默认测试不访问网络。真实请求还要 `LLM_LIVE_TESTS=1`。Agent 仍默认使用 FakeLLM。

## 建议目录

参考实现包名为 `skill_mcp`。

```text
08-skill-mcp/
├── skills/summarize/SKILL.md
├── skill_mcp/
├── eval/
├── tests/
├── pyproject.toml
├── .env.example
└── README.md
```

## 起步建议

先写 Skill 解析和 registry 的拒绝测试，再接 MCP 消息。对照 Project 5：bridge 不能绕过 ACL。

## 里程碑

- [ ] M1：解析 `SKILL.md` 的版本、触发条件和工具名单
- [ ] M2：registry 带版本，默认拒绝未知角色
- [ ] M3：MCP list/call，角色由 client 持有
- [ ] M4：smoke test 与预算拒绝
- [ ] M5：eval 与 baseline

## 验收

- [ ] summarize Skill 只能带动 `read_file`
- [ ] Skill 未列出的工具不会进入 handler
- [ ] Skill 列出了 shell，reader 仍然 `unauthorized`
- [ ] 结果里能看到 Skill 版本和工具版本
- [ ] Fake 路径下 pytest 与 eval 通过

## 常见易错

- 让 Skill 直接调用 handler。
- 相信工具参数里的 `role`。
- 把这份教学桥接写成「已经兼容生产 MCP」。

## 延伸

- [Skill 工程](../topics/skills-engineering.md)
- [MCP 决策地图](../topics/mcp.md)
- 上一项目：[Coding Agent](./07-coding-agent.md)
- 下一项目：[Browser Research Agent](./09-browser-research-agent.md)

## 导航

- 返回项目线：[README](./README.md)
- 参考实现：[playground/projects/08-skill-mcp](../../playground/projects/08-skill-mcp/)
