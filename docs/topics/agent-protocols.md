# Agent 协议：MCP、A2A、ACP

> 定位：三个常被一起提到的协议各自解决哪一种互操作。MCP 的发现、调用、供应链 canonical 仍是 [MCP 决策地图](./mcp.md)。本页只做对比，并给出最小消息契约，方便看出「还没必要上协议」的情况。

## 前置知识

- 本地 Tool registry 与 ACL（[Tool Calling](../11-agent-core/01-tool-calling.md)）
- supervisor 的输入输出 schema（[Multi-Agent](../11-agent-core/06-multi-agent.md)）
- [Skill 工程](./skills-engineering.md) 中的职责边界

## 学习目标

1. 能说出 MCP、A2A、ACP 各解决什么，不把它们当成同一种「Agent 标准」。
2. 能判断本地 registry 何时够用，何时才值得接 MCP 或 A2A。
3. 能读一份最小消息契约，并指出授权仍然在协议之外。

## 重点分级

| 级别 | 内容 |
|------|------|
| **必掌握** | 本地工具调用不等于协议；授权不在协议里自动完成 |
| **建议掌握** | 三者定位、最小消息字段、何时不上 |
| **了解即可** | 具体传输版本、厂商扩展字段。以你接入时的规范为准 |

## 核心概念

| 协议 | 要连接的双方 | 典型问题 |
|------|----------------|----------|
| MCP | 宿主应用 ↔ 工具服务器 | 如何发现并调用外部工具、资源和提示 |
| A2A | Agent ↔ Agent | 如何把任务交给另一个服务中的 Agent 并取回状态 |
| ACP | 编辑器 / IDE ↔ coding agent | 如何用统一消息驱动编程代理（实现以当时规范为准） |

三者都可以用 JSON 消息表达。它们都不替换 `authorize`、幂等和评测。

## 为什么

本地函数调用在一个进程里已经能发现工具。协议的成本来自版本、传输、身份和供应链。过早引入，只会得到两套名单和一条更难测的路径。过晚引入，则每一个客户端都在重复实现发现和任务状态。

## 怎么做

按问题选择，而不是按名词选择：

| 你的情况 | 选择 |
|----------|------|
| 工具是本进程函数，调用方只有自己的 Agent | 本地 Tool registry |
| 多个客户端要复用同一组工具，或工具在另一个进程 | MCP。细节走 [mcp.md](./mcp.md) |
| 子任务要交给另一个独立部署的 Agent，并需要任务状态 | A2A。本机两个函数不要用它 |
| 编辑器要驱动仓库里的编程代理 | ACP 一类的宿主协议。能力边界仍是 [coding harness](./coding-agent-harness.md) |

最小契约只保留能测试的字段。下面用教学用的 JSON 形状示意，不是某一家规范的完整复制：

```json
{
  "message_id": "01HZX",
  "type": "task.request",
  "from": "supervisor",
  "to": "worker.search",
  "task": {"id": "t1", "input": {"query": "token budget"}},
  "constraints": {"max_steps": 4, "tools": ["search"]}
}
```

响应要能区分完成、拒绝和需要人工：

```json
{
  "message_id": "01HZY",
  "type": "task.result",
  "in_reply_to": "01HZX",
  "status": "completed",
  "output": {"citations": ["doc-1"]}
}
```

`tools` 是允许名单的声明，服务端仍用自己的 ACL 再判一次。不认识的 `type` 要拒绝，不能当成成功。

## 最小示例

```python
def handle(message: dict, acl: set[str]) -> dict:
    if message["type"] != "task.request":
        return {"type": "task.result", "status": "rejected", "error": "unknown_type"}
    requested = set(message["constraints"]["tools"])
    if not requested <= acl:
        return {"type": "task.result", "status": "rejected", "error": "unauthorized"}
    return {"type": "task.result", "status": "completed", "in_reply_to": message["message_id"]}
```

Project 8 用同一思想实现进程内的 `tools/list` 与 `tools/call`，用来理解 MCP 的形状，而不是宣称兼容某一版官方 SDK。

## 易错点

| 错法 | 会发生什么 |
|------|------------|
| 协议消息里的角色字段直接变成权限 | 调用方自己给自己授权 |
| 为两个本地函数引入 A2A | 多了序列化，没有多了隔离 |
| 把 MCP resources 当系统提示 | 不可信文本升格为指令 |
| 教学桥接假装是完整官方实现 | 版本一变，示例代码被当成生产客户端 |

## 自检

- [ ] 能给 MCP、A2A、ACP 各举一个该用和一个不该用的场景
- [ ] 能指出消息契约里哪一个字段不能单独当作授权
- [ ] 能说明 Project 5 的进程内 MCP bridge 为什么仍然走 Registry

## 和主线、项目的关系

- [MCP 决策地图](./mcp.md)
- [Multi-Agent](../11-agent-core/06-multi-agent.md) 的 supervisor
- [Project 5](../projects/05-tool-agent.md) 的 MCP bridge
- [Project 8](../projects/08-skill-mcp.md) 的 Skill 与 MCP 教学桥接

## 导航

- 专题目录：[README](./README.md)
- 安全：[Agent Security](../12-agent-production/03-security.md)
