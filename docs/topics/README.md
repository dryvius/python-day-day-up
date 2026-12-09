# 专题（非主线编号）

主线仍是模块 01～12。本目录放**加深专题**：不占大模块名额，学有余力或项目卡壳时再读。

约定见 [`../CONVENTIONS.md`](../CONVENTIONS.md)（Python ≥ 3.11、FakeLLM、刻意简化清单）。

## 这一线是什么（也是什么不是）

| | 专题（本目录） | 主线 `docs/01～12` | 项目 `docs/projects/` |
|---|---|---|---|
| **产出** | 决策地图 + 进阶边界 + 何时上/不上 | 辅导正文（为什么→怎么写→跑一下） | 规格与验收 |
| **默认** | **了解即可**；有评测/卡壳再深挖 | 必掌握按章自检 | 阶段性做 |
| **不要** | 代替主线 Memory / Eval 章 | 代替专题的「业界名词对照」 | 在这里写完整实现 |

先过主线门槛，再读专题；专题里的「工程清单」不过关时，**不要**上图谱 / 平台级 harness。

## 专题列表

| 专题 | 说明 | 主线挂靠 | 何时读 |
|------|------|----------|--------|
| [记忆工程进阶](./memory-engineering.md) | 摘要树 / 图谱 / 向量长期记忆 / OS 式记忆地图 | [11 · Memory](../11-agent-core/05-agent-memory.md) + playground Store | Store 污染单测已绿，仍不够用时 |
| [Agent Harness 总览](./agent-harness.md) | Runtime 外壳 vs Eval harness，名词不打架 | [11 手写 Agent](../11-agent-core/02-handwritten-agent.md) · [12 Eval](../12-agent-production/01-evaluation.md) | 做 Project 5/6 或对接业界「harness」说法时 |
| [MCP 决策地图](./mcp.md) | 工具发现/调用/transport、自研 Registry、授权与供应链 | [11 Tool Calling](../11-agent-core/01-tool-calling.md) · [12 Security](../12-agent-production/03-security.md) | 要接第三方 MCP server 或让工具跨客户端复用时 |
| [上下文工程](./context-engineering.md) | 分层、压缩触发、状态快照、压缩回归 | [09 Context Packer](../09-ai-llm/05-context-packer.md) | 长任务把原文不断塞进窗口时 |
| [Skill 工程](./skills-engineering.md) | Skill / Prompt / Tool / MCP 的边界与 `SKILL.md` | [11 Tool Calling](../11-agent-core/01-tool-calling.md) · [Project 8](../projects/08-skill-mcp.md) | 要把步骤说明做成可版本化、可验收的包时 |
| [Agent 协议](./agent-protocols.md) | MCP、A2A、ACP 的定位；本地 registry 何时够用 | [MCP 决策地图](./mcp.md) · [11 Multi-Agent](../11-agent-core/06-multi-agent.md) | 开始比较跨进程协议，而不是再包一层函数时 |
| [Coding Agent Harness](./coding-agent-harness.md) | 工作区、补丁、测试、shell 审批、会话压缩 | [Agent Harness 总览](./agent-harness.md) · [Project 7](../projects/07-coding-agent.md) | 任务是改仓库而不是通用对话时 |
| [长任务](./long-running-agents.md) | 意图与完成检查点、崩溃后不重复执行、暂停和取消 | [Project 7](../projects/07-coding-agent.md) · [上下文工程](./context-engineering.md) | 任务要跨过一次进程退出，而不是只跑完一个函数时 |
| [多 Agent](./multi-agent.md) | 研究、写作、审阅和退回；转发上限；与单 Agent 对照 | [Multi-Agent](../11-agent-core/06-multi-agent.md) · [Agent 协议](./agent-protocols.md) | 要看分工是否值得多花转发次数时 |
| [执行环境](./agent-infrastructure.md) | 受控子进程、沙箱、队列和隔离各自挡住什么 | [Project 7](../projects/07-coding-agent.md) · [长任务](./long-running-agents.md) | 要把超时或 shell=False 说成沙箱之前 |
| [个人助手记忆](./personal-agent.md) | 对话历史、工作记忆、长期记忆、知识库；提示词只用窗口 | [11 · Memory](../11-agent-core/05-agent-memory.md) · [Memory Store](../../playground/11-agent-core/memory/) | 要把整段历史塞进提示词之前 |
| [任务级评测](./agent-evaluation.md) | 同一张卡片读四份报告；缺的指标保持未测量 | [12 · Evaluation](../12-agent-production/01-evaluation.md) · [Project 7](../projects/07-coding-agent.md) | 要把 pytest 通过率当成任务成功率之前 |
| [浏览器与 Computer Use](./browser-computer-use.md) | 公开网页、动作审计、失败恢复、人工确认 | [12 Security](../12-agent-production/03-security.md) · [Project 9](../projects/09-browser-research-agent.md) | 要碰页面或桌面，而不是只调 API 时 |
| [Agent 前沿地图](./agent-frontiers.md) | 自进化、Agentic RL、具身、长运行、Infra；选修，不要求训练 | [12 Evaluation](../12-agent-production/01-evaluation.md) | 主线 11～12 已通过，想判断哪些名词先不学时 |

## 可跑示例

- Memory Store：[`../../playground/11-agent-core/memory/`](../../playground/11-agent-core/memory/)
- Eval harness：[`../../playground/12-agent-production/evaluation/`](../../playground/12-agent-production/evaluation/)
- Tool Agent / MCP bridge：[`../../playground/projects/05-tool-agent/`](../../playground/projects/05-tool-agent/)
- Coding harness：[Project 7](../../playground/projects/07-coding-agent/)
- Skill 与 MCP：[Project 8](../../playground/projects/08-skill-mcp/)
- 浏览器研究：[Project 9](../../playground/projects/09-browser-research-agent/)
- 多 Agent 流水线：[`../../playground/11-agent-core/multi-agent/`](../../playground/11-agent-core/multi-agent/)
- 个人助手上下文：[`../../playground/11-agent-core/personal-agent/`](../../playground/11-agent-core/personal-agent/)
- 任务评测对照卡：[`../../playground/12-agent-production/task-scorecard/`](../../playground/12-agent-production/task-scorecard/)

## 建议读法

```text
主线章节自检通过
  → 跑通对应 playground
  →（卡壳 / 要选型）再读专题地图
  → 有评测证明收益，再上进阶实现
```

已有专题仍按各自原有结构阅读。后加的专题使用：定位 → 前置 → 学习目标 → 核心概念 → 为什么 → 怎么做 → 最小示例 → 易错 → 自检 → 导航。`python scripts/check_docs.py` 会核对这些标题还在，也会检查本目录的相对链接。前沿地图没有主线必修。

## 导航

- 返回总览：[../../README.md](../../README.md)
- 约定：[../CONVENTIONS.md](../CONVENTIONS.md)
- 项目线：[../projects/README.md](../projects/README.md)
